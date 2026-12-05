"""Daily AI token allowances are enforced on the server, before the model is called."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.plan_checker import start_of_utc_day
from app.models.payment import AIUsageLog
from app.models.user import User
from app.services.ai_agents.llm_manager import Provider, llm_manager
from app.tests.conftest import API, register_and_login, set_plan
from app.tests.fakes import FakeLLM


@pytest.fixture
def model(monkeypatch):
    llm = FakeLLM(text="answer", usage=(500, 3))
    monkeypatch.setattr(llm_manager, "providers", [Provider("gemini", "g", llm)])
    return llm


async def _user(client, session, plan):
    email, headers = await register_and_login(client)
    await set_plan(session, email, plan)
    user = (await session.execute(select(User).where(User.email == email))).scalars().one()
    return user, headers


async def _spend(session, user, tokens, action="ask_ai", created_at=None):
    log = AIUsageLog(user_id=user.id, action=action, tokens_used=tokens)
    if created_at is not None:
        log.created_at = created_at
    session.add(log)
    await session.commit()


async def _ask(client, headers):
    return await client.post(f"{API}/ai/ask", headers=headers, json={"question": "Q?", "context": "Article"})


async def test_free_user_over_limit_is_refused_before_the_model_runs(client, session, model):
    user, headers = await _user(client, session, "free")
    await _spend(session, user, 1_000, action="support_chat")

    res = await client.post(f"{API}/support/chat", headers=headers, json={"message": "hi"})
    assert res.status_code == 429
    assert res.json()["detail"]["error_code"] == "AI_TOKEN_LIMIT"
    assert model.calls == 0


async def test_pro_limit_is_10000(client, session, model):
    user, headers = await _user(client, session, "pro")
    await _spend(session, user, 9_999)
    assert (await _ask(client, headers)).status_code == 200

    await _spend(session, user, 10)
    res = await _ask(client, headers)
    assert res.status_code == 429 and "10,000" in res.json()["detail"]["message"]


async def test_deep_analysis_and_yesterday_do_not_count(client, session, model):
    user, headers = await _user(client, session, "pro")
    await _spend(session, user, 50_000, action="process_article")
    await _spend(session, user, 50_000, created_at=start_of_utc_day() - timedelta(minutes=1))
    assert (await _ask(client, headers)).status_code == 200


async def test_usage_is_metered_from_real_output_tokens(client, session, model):
    user, headers = await _user(client, session, "pro")
    assert (await _ask(client, headers)).status_code == 200

    logs = (await session.execute(
        select(AIUsageLog).where(AIUsageLog.user_id == user.id, AIUsageLog.action == "ask_ai")
    )).scalars().all()
    assert [log.tokens_used for log in logs] == [3]  # the provider's output count

    usage = (await client.get(f"{API}/auth/me/usage", headers=headers)).json()
    assert usage["daily_tokens"] == 3 and usage["limit_daily"] == 10_000


async def test_unmetered_compare_endpoint_is_gone(client, session):
    _, headers = await _user(client, session, "pro")
    res = await client.post(f"{API}/ai/compare", headers=headers, json=["a", "b"])
    assert res.status_code == 404
