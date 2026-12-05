"""The free plan's one-feed-refresh-a-day limit is enforced by the API, not only the UI."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.models.user import User
from app.tests.conftest import API, register_and_login, set_plan


async def test_free_user_gets_one_refresh_per_day(client, session):
    email, headers = await register_and_login(client)
    await set_plan(session, email, "free")

    # Building the day's feed is not a refresh; the first refresh is allowed.
    assert (await client.get(f"{API}/news/feed", headers=headers)).status_code == 200
    assert (await client.get(f"{API}/news/feed?refresh=true", headers=headers)).status_code == 200
    res = await client.get(f"{API}/news/feed?refresh=true", headers=headers)
    assert res.status_code == 403 and "1 feed refresh per day" in res.json()["detail"]

    # Reading the cached feed is still fine.
    assert (await client.get(f"{API}/news/feed", headers=headers)).status_code == 200


async def test_rebuilding_an_expired_feed_does_not_use_the_free_refresh(client, session):
    from app.models.daily_cache import UserDailyCache

    email, headers = await register_and_login(client)
    await set_plan(session, email, "free")
    assert (await client.get(f"{API}/news/feed", headers=headers)).status_code == 200

    # Next day: yesterday's feed has expired and is rebuilt on the first read.
    user_id = (await session.execute(select(User.id).where(User.email == email))).scalar_one()
    await session.execute(
        update(UserDailyCache).where(UserDailyCache.user_id == user_id)
        .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    )
    await session.commit()
    assert (await client.get(f"{API}/news/feed", headers=headers)).status_code == 200

    usage = (await client.get(f"{API}/auth/me/usage", headers=headers)).json()
    assert usage["news_refresh_available"] is True
    assert (await client.get(f"{API}/news/feed?refresh=true", headers=headers)).status_code == 200


async def test_free_user_can_refresh_again_the_next_day(client, session):
    email, headers = await register_and_login(client)
    await set_plan(session, email, "free")
    await session.execute(
        update(User).where(User.email == email)
        .values(last_news_refresh_date=datetime.now(timezone.utc) - timedelta(days=1))
    )
    await session.commit()
    assert (await client.get(f"{API}/news/feed?refresh=true", headers=headers)).status_code == 200


async def test_pro_user_refreshes_without_limit(client, session):
    email, headers = await register_and_login(client)
    await set_plan(session, email, "pro")
    for _ in range(3):
        assert (await client.get(f"{API}/news/feed?refresh=true", headers=headers)).status_code == 200
