"""The free plan's one-feed-refresh-a-day limit is enforced by the API, not only the UI."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from app.models.user import User
from app.tests.conftest import API, register_and_login, set_plan


async def test_free_user_gets_one_refresh_per_day(client, session):
    email, headers = await register_and_login(client)
    await set_plan(session, email, "free")

    assert (await client.get(f"{API}/news/feed", headers=headers)).status_code == 200
    res = await client.get(f"{API}/news/feed?refresh=true", headers=headers)
    assert res.status_code == 403 and "1 feed refresh per day" in res.json()["detail"]

    # Reading the cached feed is still fine.
    assert (await client.get(f"{API}/news/feed", headers=headers)).status_code == 200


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
