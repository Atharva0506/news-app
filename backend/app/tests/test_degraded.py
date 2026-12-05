"""A node whose LLM call fails is marked degraded, and partial results are not cached or charged."""
import json
import uuid

from sqlalchemy import select

from app.services.analysis_cache import content_hash, get_analysis
from app.models.user import User
from app.services.ai_agents.graph import news_graph
from app.services.ai_agents.llm_manager import Provider, llm_manager
from app.tests.conftest import API, register_and_login, set_plan
from app.tests.fakes import FakeLLM

FULL = json.dumps({
    "quality_score": 0.9, "category": "Technology", "sentiment": "Neutral", "tags": ["a"],
    "summary_short": "short", "summary_detail": "detail",
    "bias_score": 0.1, "bias_explanation": "balanced",
})
# Valid JSON, but without the summary and bias fields.
PARTIAL = json.dumps({"quality_score": 0.9, "category": "Technology", "sentiment": "Neutral"})

STATE = {"article_id": "a", "title": "T", "content": "C", "is_premium": True, "quality_score": 1.0}


def only(monkeypatch, llm):
    monkeypatch.setattr(llm_manager, "providers", [Provider("gemini", "g", llm)])


async def test_failed_nodes_are_marked_degraded(monkeypatch):
    only(monkeypatch, FakeLLM("error"))
    final = await news_graph.ainvoke(STATE)
    assert final["degraded"] == ["collector", "classifier", "summarizer", "bias"]
    assert final["summary_short"] == "Summary unavailable."
    assert final["bias_score"] is None  # not a fake "neutral" 0.0


async def test_incomplete_output_is_degraded_not_silently_defaulted(monkeypatch):
    only(monkeypatch, FakeLLM(text=PARTIAL))
    final = await news_graph.ainvoke(STATE)
    assert final["degraded"] == ["summarizer", "bias"]
    assert final["category"] == "Technology"


async def test_complete_run_has_no_degraded_steps(monkeypatch):
    only(monkeypatch, FakeLLM(text=FULL))
    final = await news_graph.ainvoke(STATE)
    assert final.get("degraded", []) == []


def _events(body: str):
    return [json.loads(line[6:]) for line in body.split("\n\n") if line.startswith("data: ")]


async def _process(client, session):
    email, headers = await register_and_login(client)
    await set_plan(session, email, "pro")
    article_id = f"art-{uuid.uuid4().hex[:8]}"
    res = await client.post(f"{API}/ai/process", headers=headers, json={
        "id": article_id, "title": "Title", "content": f"Body {article_id}",  # unique: no cache hit
    })
    assert res.status_code == 200
    complete = next(e for e in _events(res.text) if e.get("status") == "complete")
    user = (await session.execute(select(User).where(User.email == email))).scalars().one()
    await session.refresh(user)
    return article_id, complete["article"], user, res.text


async def test_partial_analysis_is_flagged_not_cached_and_not_charged(client, session, monkeypatch):
    only(monkeypatch, FakeLLM(text=PARTIAL))
    article_id, article, user, body = await _process(client, session)

    assert article["degraded"] is True
    assert article["degraded_steps"] == ["summarizer", "bias"]
    assert "Partial analysis" in body
    assert await get_analysis(session, content_hash("Title", f"Body {article_id}")) is None
    assert user.deep_analysis_count == 0


async def test_full_analysis_is_cached_and_charged(client, session, monkeypatch):
    only(monkeypatch, FakeLLM(text=FULL))
    article_id, article, user, body = await _process(client, session)

    assert article["degraded"] is False and article["degraded_steps"] == []
    assert "Partial analysis" not in body
    assert (await get_analysis(session, content_hash("Title", f"Body {article_id}")))["summary_short"] == "short"
    assert user.deep_analysis_count == 1


async def test_report_text_has_real_line_breaks(client, session, monkeypatch):
    only(monkeypatch, FakeLLM(text=FULL))
    _, _, _, body = await _process(client, session)
    report = "".join(e.get("text", "") for e in _events(body))
    assert "\\n" not in report  # no literal backslash-n shown to the user
    assert report.startswith("**Deep Analysis Report**\n\n")
    assert "**Summary**: short\n\n" in report


async def test_deep_analysis_reservation_is_atomic(client, session, test_engine):
    """Five parallel reservations by one Pro user: exactly three succeed."""
    import asyncio

    from fastapi import HTTPException
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.core.plan_checker import reserve_deep_analysis

    email, _ = await register_and_login(client)
    await set_plan(session, email, "pro")
    make_session = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)

    async def attempt():
        async with make_session() as s:
            user = (await s.execute(select(User).where(User.email == email))).scalars().one()
            try:
                await reserve_deep_analysis(user, s)
                return True
            except HTTPException as e:
                assert e.status_code == 403
                return False

    results = await asyncio.gather(*(attempt() for _ in range(5)))
    assert results.count(True) == 3

    user = (await session.execute(select(User).where(User.email == email))).scalars().one()
    await session.refresh(user)
    assert user.deep_analysis_count == 3


async def test_analysis_cache_is_keyed_by_content_not_client_id(client, session, monkeypatch):
    llm = FakeLLM(text=FULL)
    only(monkeypatch, llm)
    title, body = f"Shared {uuid.uuid4().hex[:6]}", "Same text for everyone"

    async def analyse(article_id, content):
        email, headers = await register_and_login(client)
        await set_plan(session, email, "pro")
        res = await client.post(f"{API}/ai/process", headers=headers, json={
            "id": article_id, "title": title, "content": content,
        })
        return next(e for e in _events(res.text) if e.get("status") == "complete")["article"]

    await analyse("feed-id-1", body)
    calls_after_first = llm.calls

    # Another user, another client-side id, same text: served from the cache.
    second = await analyse("feed-id-2", body)
    assert llm.calls == calls_after_first
    assert second["id"] == "feed-id-2" and second["summary_short"] == "short"

    # Reusing the first id with different text does not return the cached result.
    await analyse("feed-id-1", "Completely different text")
    assert llm.calls > calls_after_first
