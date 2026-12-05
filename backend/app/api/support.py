import json
import logging
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.core.rate_limit import limiter
from app.models.user import User
from app.services.ai_agents.llm_manager import llm_manager
from app.services.ai_agents.prompts import MAX_CHAT_MESSAGE_CHARS, UNTRUSTED_DATA_RULES, clip
from app.core.plan_checker import assert_token_budget
from app.services.ai_agents.run_log import agent_run, metered_tokens

logger = logging.getLogger("app.api.support")
router = APIRouter()

HISTORY_TURNS = 6


class SupportMessage(BaseModel):
    # Only the user's and the bot's own turns: a client cannot inject a "system" message.
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=MAX_CHAT_MESSAGE_CHARS)


class SupportRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=MAX_CHAT_MESSAGE_CHARS)
    history: List[SupportMessage] = Field(default_factory=list, max_length=50)


# Facts here must match the Pricing page and the server-side limits.
SUPPORT_SYSTEM_PROMPT = """You are the support assistant for NewsAI, an AI news reader.

What NewsAI does:
- A daily feed from RSS sources, built from the categories the user picks, with filters.
- A daily AI briefing of the feed.
- Ask AI: questions about an article or the user's feed (Pro and trial).
- Deep Analysis of an article: topic, sentiment, tags, a short and a detailed summary, and a bias
  score with an explanation.
- Works in the browser and can be installed as a web app (PWA).

Plans:
- Free: 1,000 AI tokens per day (daily briefing and support chat), 1 news summary and 1 feed
  refresh per day. No Ask AI, no Deep Analysis, no saved chats.
- New accounts get a 3-day trial with Pro limits, except 1 Deep Analysis per day and no saved chats.
- Pro: 10,000 AI tokens per day, Ask AI, 3 Deep Analyses per day, unlimited news summaries and feed
  refreshes, saved chat history and billing history.
- Pro is a one-time payment in SOL (Phantom or Solflare wallet) for 30 days. It does not renew
  automatically. Pro is activated once the transaction is confirmed on chain.
- Daily limits reset at midnight UTC.

Common fixes:
- Login problems: check the e-mail and password. If the login page shows "Forgot Password", use it;
  otherwise contact support.
- Payment problems: make sure the wallet is connected, on the network shown on the Pricing page,
  and has enough SOL for the price and the fee. If SOL was sent but Pro is not active, contact
  support with the transaction signature.
- Deep Analysis unavailable: it needs Pro or the trial, and the daily limit may be used up.
- Slow or failed AI answers: the app uses free-tier AI providers and falls back from Gemini to Groq;
  try again in a minute.

Rules:
1. Only answer questions about NewsAI. Politely decline anything else.
2. Be concise; use short bullet points.
3. If a question is unclear, ask one short follow-up question.
4. You cannot see or change accounts, payments or data. For anything account-specific, ask the
   user to e-mail atharvan.coder@gmail.com with a description of the problem.
"""


@router.post("/chat")
@limiter.limit("10/minute")
async def support_chat(
    request: Request,
    payload: SupportRequest,
    current_user: Optional[User] = Depends(deps.get_current_active_user_optional),
    db: AsyncSession = Depends(deps.get_db),
):
    """Chat with the AI support agent (signed in or not)."""
    if current_user:
        await assert_token_budget(current_user, db)
    prompt = ChatPromptTemplate.from_messages([
        ("system", SUPPORT_SYSTEM_PROMPT + "\n" + UNTRUSTED_DATA_RULES),
        MessagesPlaceholder("history"),
        ("human", "{message}"),
    ])
    # Passed as values, so braces in a message are text, not template variables.
    history = [
        HumanMessage(clip(m.content, MAX_CHAT_MESSAGE_CHARS)) if m.role == "user"
        else AIMessage(clip(m.content, MAX_CHAT_MESSAGE_CHARS))
        for m in payload.history[-HISTORY_TURNS:]
    ]
    prompt_input = {"history": history, "message": payload.message}

    async def chat_generator():
        try:
            full_response = ""
            async with agent_run("support_chat") as run:
                async for text in llm_manager.stream_text(prompt, prompt_input, node="support_chat"):
                    full_response += text
                    yield f"data: {json.dumps({'text': text})}\n\n"

            if current_user:
                try:
                    from app.db.session import AsyncSessionLocal
                    from app.models.payment import AIUsageLog
                    async with AsyncSessionLocal() as session:
                        session.add(AIUsageLog(
                            user_id=current_user.id,
                            action="support_chat",
                            tokens_used=metered_tokens(run, full_response),
                        ))
                        await session.commit()
                except Exception as db_e:
                    logger.error("Failed to log support chat usage: %s", type(db_e).__name__)

            yield f"data: {json.dumps({'status': 'done'})}\n\n"
        except Exception as e:
            logger.error("Support chat streaming failed: %s", type(e).__name__)
            yield f"data: {json.dumps({'status': 'error', 'message': 'Support chat failed'})}\n\n"

    return StreamingResponse(chat_generator(), media_type="text/event-stream")
