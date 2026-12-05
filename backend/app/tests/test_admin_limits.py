"""Superusers get the "admin" limits whatever their plan: much higher, but still capped."""
from sqlalchemy import select, update

from app.core.plan_checker import (
    DAILY_TOKEN_LIMITS,
    DEEP_ANALYSIS_LIMITS,
    limits_plan,
    release_deep_analysis,
    reserve_deep_analysis,
)
from app.models.user import User
from app.tests.conftest import API, register_and_login, set_plan


async def make_superuser(session, email):
    await session.execute(update(User).where(User.email == email).values(is_superuser=True))
    await session.commit()


async def get_user(session, email):
    session.expire_all()
    return (await session.execute(select(User).where(User.email == email))).scalar_one()


async def test_usage_reports_admin_limits_for_a_superuser(client, session):
    email, headers = await register_and_login(client)
    before = (await client.get(f"{API}/auth/me/usage", headers=headers)).json()
    assert before["limit_daily"] == DAILY_TOKEN_LIMITS["trial"]
    assert before["deep_analysis_limit"] == DEEP_ANALYSIS_LIMITS["trial"]

    await make_superuser(session, email)
    after = (await client.get(f"{API}/auth/me/usage", headers=headers)).json()
    assert after["plan_type"] == "trial"  # the plan itself does not change
    assert after["limit_daily"] == DAILY_TOKEN_LIMITS["admin"]
    assert after["deep_analysis_limit"] == DEEP_ANALYSIS_LIMITS["admin"]


async def test_superuser_gets_more_deep_analyses_but_is_still_capped(client, session, monkeypatch):
    monkeypatch.setitem(DEEP_ANALYSIS_LIMITS, "admin", 3)  # small cap to keep the test short
    email, _ = await register_and_login(client)
    await make_superuser(session, email)
    user = await get_user(session, email)
    assert limits_plan(user) == "admin"

    for _ in range(3):  # a trial user would be stopped after 1
        await reserve_deep_analysis(user, session)
    try:
        await reserve_deep_analysis(user, session)
        raised = False
    except Exception as e:  # HTTPException
        raised = getattr(e, "status_code", None) == 403
    assert raised
    await release_deep_analysis(user, session)


async def test_free_plan_superuser_is_not_held_to_free_limits(client, session):
    email, headers = await register_and_login(client)
    await set_plan(session, email, "free")
    await make_superuser(session, email)
    for _ in range(2):
        res = await client.get(f"{API}/news/feed?refresh=true", headers=headers)
        assert res.status_code == 200, res.text
    user = await get_user(session, email)
    await reserve_deep_analysis(user, session)  # free users cannot analyse at all
    await release_deep_analysis(user, session)


async def test_regular_user_limits_are_unchanged(client, session):
    email, _ = await register_and_login(client)
    user = await get_user(session, email)
    assert limits_plan(user) == "trial"
    await reserve_deep_analysis(user, session)
    try:
        await reserve_deep_analysis(user, session)
        raised = False
    except Exception as e:
        raised = getattr(e, "status_code", None) == 403
    assert raised
