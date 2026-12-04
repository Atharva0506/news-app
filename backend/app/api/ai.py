import logging
import json
import asyncio
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Body
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc
from pydantic import BaseModel, Field

from app.api import deps
from app.core.config import settings
from app.models.user import User
from app.models.news import UserPreference
from app.models.daily_cache import UserDailyCache
from app.models.payment import AIUsageLog
from app.services.ai_agents.graph import news_graph
from app.services.analysis_cache import content_hash, get_analysis, save_analysis
from app.services.ai_agents.llm_manager import LLMUnavailableError, llm_manager
from app.services.ai_agents.prompts import (
    MAX_CONTEXT_CHARS,
    MAX_QUESTION_CHARS,
    UNTRUSTED_DATA_RULES,
    tagged,
)
from app.services.ai_agents.run_log import agent_run, metered_tokens
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from app.core.plan_checker import (
    assert_token_budget,
    release_deep_analysis,
    reserve_deep_analysis,
)

logger = logging.getLogger("app.api.ai")
router = APIRouter()

REPORT_HEADER = "**Deep Analysis Report**\n\n"

ASK_SYSTEM_PROMPT = """You are the AI news assistant for NewsAI.
The <context> tags hold either the article the user selected or headlines from the user's own feed.
The <question> tags hold the user's question.

- If the context is a selected article, answer strictly from that article.
- If the context is the user's feed, answer from it when it covers the question. Otherwise give a
  short general answer and say the topic was not in their current feed.
- Be clear and well structured. Use Markdown text formatting only."""


def _report_markdown(data: dict) -> str:
    """The analysis as Markdown, with real line breaks."""
    score = data.get("bias_score")
    tags = data.get("tags") or []
    return (
        f"**Summary**: {data.get('summary_short') or 'N/A'}\n\n"
        f"**Sentiment**: {data.get('sentiment') or 'Neutral'}\n\n"
        f"**Bias Analysis**: {data.get('bias_explanation') or 'N/A'}"
        f" (Score: {'n/a' if score is None else score})\n\n"
        f"**Detailed Summary**:\n{data.get('summary_detail') or 'N/A'}\n\n"
        f"**Tags**: {', '.join(tags) if tags else 'None'}"
    )

class ArticleContext(BaseModel):
    id: str
    title: str
    description: Optional[str] = ""
    content: Optional[str] = ""
    author: Optional[str] = None
    published_at: Optional[str] = None
    url: Optional[str] = None

@router.post("/process")
async def process_article(
    article: ArticleContext,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user)
) -> Any:

    if not article.content and not article.description:
        raise HTTPException(status_code=400, detail="Article content or description is required for analysis.")

    # Taken now, so parallel requests cannot exceed the daily limit.
    await reserve_deep_analysis(current_user, db)

    # Same title and text analysed before (by anyone): reuse the stored result.
    cache_key = content_hash(article.title, article.content or article.description)
    cached_result = await get_analysis(db, cache_key)
    if cached_result:
        cached_result["id"] = article.id
        logger.info("Cache HIT for article %s", article.id)
        # A cached analysis still counts as one of today's analyses (reserved above).

        async def cached_stream():
            yield f"data: {json.dumps({'status': 'starting', 'message': 'Loading cached analysis...'})}\n\n"
            await asyncio.sleep(0.5)
            
            yield f"data: {json.dumps({'text': REPORT_HEADER})}\n\n"
            report_body = _report_markdown(cached_result)
            for word in report_body.split(" "):
                yield f"data: {json.dumps({'text': word + ' '})}\n\n"
                await asyncio.sleep(0.01)
                
            yield f"data: {json.dumps({'status': 'complete', 'article': cached_result})}\n\n"
        return StreamingResponse(cached_stream(), media_type="text/event-stream")

    async def event_generator():
        initial_state = {
            "article_id": article.id,
            "title": article.title,
            "content": article.content or article.description,
            "is_premium": current_user.is_premium,
            "quality_score": 1.0
        }

        yield f"data: {json.dumps({'status': 'starting', 'message': 'Initializing AI Agents...'})}\n\n"

        settled = False  # True once the reservation is kept or given back
        try:
            accumulated_state = initial_state.copy()
            degraded_steps: List[str] = []
            async with agent_run("process", article_id=article.id):
                async for chunk in news_graph.astream(initial_state):
                    for key, val in chunk.items():
                        if isinstance(val, dict):
                            degraded_steps.extend(val.get("degraded") or [])
                            accumulated_state.update(val)

                        agent_name = key
                        messages = {
                            "collector": "Gathering and cleaning content...",
                            "classifier": "Classifying topic and sentiment...",
                            "summarizer": "Generating concise summaries...",
                            "bias": "Analyzing political bias...",
                        }
                        msg = messages.get(agent_name, f"Processing {agent_name}...")
                        yield f"data: {json.dumps({'status': 'progress', 'agent': agent_name, 'message': msg})}\n\n"

            # Estimate tokens from accumulated output (~4 chars per token)
            estimated_tokens = sum(len(str(v)) for v in accumulated_state.values() if isinstance(v, str)) // 4
            log = AIUsageLog(
                user_id=current_user.id,
                action="process_article",
                tokens_used=max(estimated_tokens, 100)
            )
            db.add(log)
            await db.commit()
            # A partial result does not use up one of the user's daily analyses.
            if degraded_steps:
                await release_deep_analysis(current_user, db)
            settled = True

            final_data = {
                "id": article.id,
                "summary_short": accumulated_state.get("summary_short"),
                "summary_detail": accumulated_state.get("summary_detail"),
                "sentiment": accumulated_state.get("sentiment"),
                "tags": accumulated_state.get("tags"),
                "bias_score": accumulated_state.get("bias_score"),
                "bias_explanation": accumulated_state.get("bias_explanation"),
                "degraded": bool(degraded_steps),
                "degraded_steps": degraded_steps,
            }

            # Store complete results only; a partial one is retried next time.
            if not degraded_steps:
                await save_analysis(db, cache_key, {k: v for k, v in final_data.items() if k != "id"})

            yield f"data: {json.dumps({'status': 'progress', 'agent': 'reporter', 'message': 'Formatting report...'})}\n\n"
            
            # Optional UX: Stream the report text itself so frontend can show words appearing
            yield f"data: {json.dumps({'text': REPORT_HEADER})}\n\n"
            await asyncio.sleep(0.1)

            if degraded_steps:
                note = (
                    f"**Partial analysis:** the {', '.join(degraded_steps)} step(s) could not run, "
                    "so those parts are placeholders. This did not count toward your daily limit.\n\n"
                )
                yield f"data: {json.dumps({'text': note})}\n\n"

            report_body = _report_markdown(final_data)

            for word in report_body.split(" "):
                yield f"data: {json.dumps({'text': word + ' '})}\n\n"
                await asyncio.sleep(0.01)

            yield f"data: {json.dumps({'status': 'complete', 'article': final_data})}\n\n"

        except Exception as e:
            if not settled:
                try:
                    await release_deep_analysis(current_user, db)
                except Exception as release_error:
                    logger.error("Could not release deep analysis: %s", type(release_error).__name__)
            status_code, detail = handle_ai_error(e)
            yield f"data: {json.dumps({'status': 'error', 'error_code': detail.get('error_code'), 'message': detail.get('message')})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS)
    article_id: Optional[str] = Field(None, max_length=128)
    # The selected article's text; longer input is cut down in the prompt.
    context: Optional[str] = Field("", max_length=100_000)

@router.post("/ask")
async def ask_ai(
    request: AskRequest,
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user)
) -> Any:
    if current_user.plan_type == "free" and not current_user.is_premium:
         raise HTTPException(status_code=403, detail="Upgrade to Pro to use AI Q&A.")
    await assert_token_budget(current_user, db)

    context_text = request.context

    # If a specific article is selected, its context is provided by the frontend.
    # No need to look up NewsArticle in DB — the frontend passes title/description/content directly.

    # If no context and no article — build context from user's cached daily feed
    if not context_text and not request.article_id:
        # Try UserDailyCache first (always populated by our feed flow)
        cache_result = await db.execute(
            select(UserDailyCache).where(UserDailyCache.user_id == current_user.id)
        )
        cache_entry = cache_result.scalars().first()

        feed_articles = []
        if cache_entry and cache_entry.news_feed:
            feed_articles = cache_entry.news_feed  # list of dicts

        if not feed_articles:
            # Fallback: fetch live from aggregator
            from app.services.providers.aggregator import news_aggregator
            live_articles = await news_aggregator.fetch_feed(limit=10, use_cache=True)
            feed_articles = [{"title": a.title, "description": a.description} for a in live_articles]

        if not feed_articles:
            return {"answer": "No articles found in your feed yet. Please refresh your news feed first, then try asking again."}

        # Keyword match against cached feed for relevance
        import re
        keywords = [w.lower() for w in re.split(r'\W+', request.question) if len(w) > 3]

        def relevance_score(art: dict) -> int:
            text = f"{art.get('title', '')} {art.get('description', '')}".lower()
            return sum(1 for kw in keywords if kw in text)

        if keywords:
            scored = sorted(feed_articles, key=relevance_score, reverse=True)
            # Take top matches (relevance > 0), fallback to most recent
            relevant = [a for a in scored if relevance_score(a) > 0][:8]
            if not relevant:
                relevant = feed_articles[:8]
        else:
            relevant = feed_articles[:8]

        context_text = "Here are recent news articles from the user's feed:\n\n"
        for art in relevant:
            title = art.get("title", "")
            desc = art.get("description", "")
            if desc and len(desc) > 400:
                desc = desc[:400] + "..."
            context_text += f"- Title: {title}\n  Summary: {desc}\n\n"

    prompt = ChatPromptTemplate.from_messages([
        ("system", ASK_SYSTEM_PROMPT + "\n\n" + UNTRUSTED_DATA_RULES),
        ("human", "{context}\n{question}"),
    ])
    prompt_input = {
        "context": tagged("context", context_text, MAX_CONTEXT_CHARS),
        "question": tagged("question", request.question, MAX_QUESTION_CHARS),
    }
    
    async def ask_generator():
        try:
            full_content = ""
            async with agent_run("ask", article_id=request.article_id) as run:
                async for text in llm_manager.stream_text(prompt, prompt_input, node="ask"):
                    full_content += text
                    yield f"data: {json.dumps({'text': text})}\n\n"
            
            try:
                from app.models.payment import AIUsageLog
                from app.db.session import AsyncSessionLocal
                async with AsyncSessionLocal() as session:
                    log = AIUsageLog(
                        user_id=current_user.id,
                        action="ask_ai",
                        tokens_used=metered_tokens(run, full_content)
                    )
                    session.add(log)
                    await session.commit()
            except Exception as db_e:
                logger.error("Failed to log ask_ai usage", exc_info=db_e)
            
            yield f"data: {json.dumps({'status': 'done'})}\n\n"

        except Exception as e:
            status_code, detail = handle_ai_error(e)
            yield f"data: {json.dumps({'status': 'error', 'error_code': detail.get('error_code'), 'message': detail.get('message')})}\n\n"

    return StreamingResponse(ask_generator(), media_type="text/event-stream")


@router.post("/compare")
async def compare_articles(
    articles: List[str] = Body(...),
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_premium_user)
) -> Any:
    if len(articles) < 2:
        raise HTTPException(status_code=400, detail="Need at least 2 articles to compare")

    combined_text = "\n\n--- Next Article ---\n\n".join(articles)

    prompt = ChatPromptTemplate.from_template(
        "Compare and contrast the following articles. Highlight key differences and similarities.\n\n{text}"
    )

    try:
        async with agent_run("compare"):
            comparison = await llm_manager.invoke(
                prompt, StrOutputParser(), {"text": combined_text}, node="compare"
            )
    except Exception as e:
         status_code, detail = handle_ai_error(e)
         raise HTTPException(status_code=status_code, detail=detail)

    estimated_tokens = len(comparison) // 4
    log = AIUsageLog(
        user_id=current_user.id,
        action="compare",
        tokens_used=max(estimated_tokens, 100)
    )
    db.add(log)
    await db.commit()

    return {"comparison": comparison}

@router.post("/feed/summary")
async def summarize_feed(
    refresh: bool = Body(False, embed=True),
    db: AsyncSession = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user)
) -> Any:
    from datetime import datetime, timezone
    from app.core.plan_checker import check_trial_expiration

    # Ensure trial status is up to date
    current_user = await check_trial_expiration(current_user, db)

    # For free users: enforce 1 summary per day
    if current_user.plan_type == "free":
        today = datetime.now(timezone.utc).date()
        if current_user.last_summary_refresh_date and current_user.last_summary_refresh_date.date() == today:
            raise HTTPException(
                status_code=403,
                detail="Free plan: 1 summary per day. Upgrade to Pro for unlimited."
            )

    if not refresh:
        existing_cache = await db.execute(
            select(UserDailyCache)
            .where(UserDailyCache.user_id == current_user.id)
            .where(UserDailyCache.expires_at > datetime.now(timezone.utc))
        )
        cache_entry = existing_cache.scalars().first()

        if cache_entry and cache_entry.summary:
            async def cached_summary_generator():
                # Provide cached summary immediately over SSE
                yield f"data: {json.dumps({'text': cache_entry.summary.get('summary', '')})}\n\n"
                yield f"data: {json.dumps({'status': 'done'})}\n\n"
            return StreamingResponse(cached_summary_generator(), media_type="text/event-stream")

    if settings.NEWS_MODE == "TEST":
        async def mock_generator():
            await asyncio.sleep(1)
            mock_text = "This is a mock daily briefing summary generated in TEST mode. The AI agents have analyzed the latest test headlines and identified key trends in technology and finance. The market is showing positive momentum, and new AI tools are being released rapidly. (Mock Data)"
            
            for word in mock_text.split(" "):
                yield f"data: {json.dumps({'text': word + ' '})}\n\n"
                await asyncio.sleep(0.05)
            
            response_data = {"summary": mock_text}
            await _update_daily_cache(db, current_user, response_data)

            yield f"data: {json.dumps({'status': 'done'})}\n\n"
        
        return StreamingResponse(mock_generator(), media_type="text/event-stream")

    await assert_token_budget(current_user, db)

    from app.services.providers.aggregator import news_aggregator

    prefs = await db.execute(select(UserPreference).where(UserPreference.user_id == current_user.id))
    prefs = prefs.scalars().first()

    category = None
    if prefs and prefs.favorite_categories:
        category = prefs.favorite_categories[0]

    try:
        articles = await news_aggregator.fetch_feed(category=category, limit=8, use_cache=True)

        if not articles:
            return {"summary": "No news in your feed yet. Try refreshing your feed first."}

        headlines = "\n\n".join(f"Title: {a.title}\nSummary: {a.description}" for a in articles[:6])
        combined_content = tagged("news", headlines, MAX_CONTEXT_CHARS)

        prompt = ChatPromptTemplate.from_messages([
            ("system",
             "Summarize the latest news highlights in the <news> tags into a single cohesive "
             "daily briefing paragraph (3-5 sentences).\n\n" + UNTRUSTED_DATA_RULES),
            ("human", "{news}"),
        ])

        async def summary_generator():
            try:
                full_summary = ""
                async with agent_run("feed_summary") as run:
                    async for text in llm_manager.stream_text(
                        prompt, {"news": combined_content}, node="feed_summary"
                    ):
                        full_summary += text
                        yield f"data: {json.dumps({'text': text})}\n\n"
                
                try:
                    from app.models.payment import AIUsageLog
                    from app.db.session import AsyncSessionLocal
                    async with AsyncSessionLocal() as session:
                        log = AIUsageLog(
                            user_id=current_user.id,
                            action="feed_summary",
                            tokens_used=metered_tokens(run, full_summary)
                        )
                        session.add(log)
                        
                        # Cache the completed summary into the DB at the end
                        response_data = {"summary": full_summary}
                        await _update_daily_cache(session, current_user, response_data)
                        await session.commit()
                except Exception as db_e:
                    logger.error("Failed to log feed summary usage", exc_info=db_e)
                
                yield f"data: {json.dumps({'status': 'done'})}\n\n"
            
            except Exception as e:
                status_code, detail = handle_ai_error(e)
                yield f"data: {json.dumps({'status': 'error', 'error_code': detail.get('error_code'), 'message': detail.get('message')})}\n\n"
        
        return StreamingResponse(summary_generator(), media_type="text/event-stream")

    except Exception as e:
        status_code, detail = handle_ai_error(e)
        raise HTTPException(status_code=status_code, detail=detail)

async def _update_daily_cache(db: AsyncSession, user: User, data: dict):
    from datetime import datetime, timezone, timedelta

    result = await db.execute(select(UserDailyCache).where(UserDailyCache.user_id == user.id))
    user_cache = result.scalars().first()

    if user_cache:
        user_cache.summary = data
        user_cache.expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
    else:
        user_cache = UserDailyCache(
            user_id=user.id,
            news_feed=None,
            summary=data,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24)
        )
        db.add(user_cache)

    user.last_summary_refresh_date = datetime.now(timezone.utc)
    db.add(user)

    await db.commit()

def handle_ai_error(e: Exception) -> tuple[int, dict]:
    if isinstance(e, LLMUnavailableError):
        if e.code == "rate_limited":
            return 429, {"error_code": "AI_RATE_LIMIT", "message": "AI limit reached. Please try again later."}
        if e.code in ("timeout", "budget_exhausted"):
            return 504, {"error_code": "AI_TIMEOUT", "message": "AI request timed out. Please try again."}
        if e.code == "safety_block":
            return 400, {"error_code": "AI_SAFETY_FILTER", "message": "Content flagged by safety filters."}
        return 503, {"error_code": "AI_SERVICE_ERROR", "message": "The AI service is unavailable. Please try again."}
    msg = str(e)
    if "quota" in msg.lower() or "429" in msg or "resourceexhausted" in msg.lower():
        return 429, {
            "error_code": "AI_RATE_LIMIT",
            "message": "AI limit reached. Please try again later."
        }
    if "deadline_exceeded" in msg.lower() or "504" in msg or "timed out" in msg.lower() or "timeout" in msg.lower():
        return 504, {
            "error_code": "AI_TIMEOUT",
            "message": "AI request timed out. Please try again."
        }
    if "recitation" in msg.lower() or "safety" in msg.lower():
         return 400, {
            "error_code": "AI_SAFETY_FILTER",
            "message": "Content flagged by safety filters."
         }
    # Never echo the exception: it can carry provider URLs, request ids or internals.
    logger.error("AI request failed: %s", type(e).__name__)
    return 503, {
        "error_code": "AI_SERVICE_ERROR",
        "message": "The AI service is unavailable. Please try again."
    }
