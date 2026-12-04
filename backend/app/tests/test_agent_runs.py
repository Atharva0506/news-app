"""The agent run log and the admin endpoints that read it."""
import json
import uuid

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.models.agent_run import AgentRun
from app.models.user import User
from app.services.ai_agents import run_log
from app.services.ai_agents.llm_manager import Provider, llm_manager
from app.tests.conftest import API, register_and_login, set_plan
from app.tests.fakes import FakeLLM

SECRET_TEXT = "UNIQUE-ARTICLE-BODY-7f3a"

ANSWER = json.dumps({
    "quality_score": 0.9, "category": "Technology", "sentiment": "Neutral", "tags": ["a"],
    "summary_short": "short", "summary_detail": "detail",
    "bias_score": 0.1, "bias_explanation": "balanced",
})


@pytest.fixture
def gemini_hangs_groq_answers(monkeypatch):
    monkeypatch.setattr(settings, "LLM_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(llm_manager, "providers", [
        Provider("gemini", "gemini-test", FakeLLM("hang")),
        Provider("groq", "groq-test", FakeLLM(text=ANSWER, usage=(100, 20))),
    ])


async def _analyse(client, session):
    email, headers = await register_and_login(client)
    await set_plan(session, email, "pro")
    article_id = f"art-{uuid.uuid4().hex[:8]}"
    res = await client.post(f"{API}/ai/process", headers=headers, json={
        # Unique text, so the content-hash cache never answers instead of the pipeline.
        "id": article_id, "title": "Title", "content": f"{SECRET_TEXT} {article_id}",
    })
    assert res.status_code == 200
    await run_log.flush()
    return email, headers, article_id


async def _make_admin(session, email):
    await session.execute(update(User).where(User.email == email).values(is_superuser=True))
    await session.commit()


async def test_pipeline_calls_are_logged_without_article_text(client, session, gemini_hangs_groq_answers):
    _, _, article_id = await _analyse(client, session)

    rows = (await session.execute(select(AgentRun).where(AgentRun.article_id == article_id))).scalars().all()
    assert sorted(r.node for r in rows) == ["bias", "classifier", "collector", "summarizer"]
    assert len({r.run_id for r in rows}) == 1
    for r in rows:
        assert (r.endpoint, r.provider, r.model) == ("process", "groq", "groq-test")
        assert r.fallback_used and r.fallback_reason == "timeout" and r.error is None
        assert (r.input_tokens, r.output_tokens) == (100, 20)
        stored = " ".join(str(getattr(r, c.name)) for c in AgentRun.__table__.columns)
        assert SECRET_TEXT not in stored


async def test_failed_calls_are_logged_with_an_error_code(client, session, monkeypatch):
    monkeypatch.setattr(settings, "LLM_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(llm_manager, "providers", [Provider("gemini", "g", FakeLLM("error"))])
    _, _, article_id = await _analyse(client, session)

    rows = (await session.execute(select(AgentRun).where(AgentRun.article_id == article_id))).scalars().all()
    assert rows and all(r.error == "provider_error" and r.provider is None for r in rows)


async def test_admin_endpoints_need_a_superuser(client, session):
    _, headers = await register_and_login(client)
    for path in ("/admin/agent-runs/failures", "/admin/agent-runs/daily"):
        assert (await client.get(f"{API}{path}", headers=headers)).status_code == 403
        assert (await client.get(f"{API}{path}")).status_code == 401


async def test_register_cannot_grant_superuser(client, session):
    email = f"user_{uuid.uuid4().hex[:12]}@example.com"
    res = await client.post(f"{API}/auth/register", json={
        "email": email, "password": "password123", "full_name": "x", "is_superuser": True,
    })
    assert res.status_code == 200
    user = (await session.execute(select(User).where(User.email == email))).scalars().one()
    assert user.is_superuser is False


async def test_admin_sees_failures_and_daily_cost(client, session, monkeypatch, gemini_hangs_groq_answers):
    email, headers, article_id = await _analyse(client, session)
    await _make_admin(session, email)

    res = await client.get(f"{API}/admin/agent-runs/failures", headers=headers)
    assert res.status_code == 200
    mine = [r for r in res.json() if r["article_id"] == article_id]
    assert len(mine) == 4 and all(r["fallback_reason"] == "timeout" for r in mine)

    res = await client.get(f"{API}/admin/agent-runs/daily", headers=headers)
    groq = next(r for r in res.json() if r["provider"] == "groq")
    assert groq["calls"] >= 4 and groq["input_tokens"] >= 400 and groq["fallbacks"] >= 4
    assert groq["cost_usd"] is None  # no prices configured

    monkeypatch.setattr(settings, "GROQ_USD_PER_MTOK_INPUT", 1.0)
    monkeypatch.setattr(settings, "GROQ_USD_PER_MTOK_OUTPUT", 2.0)
    res = await client.get(f"{API}/admin/agent-runs/daily", headers=headers)
    groq = next(r for r in res.json() if r["provider"] == "groq")
    expected = (groq["input_tokens"] * 1.0 + groq["output_tokens"] * 2.0) / 1_000_000
    assert groq["cost_usd"] == pytest.approx(expected)
