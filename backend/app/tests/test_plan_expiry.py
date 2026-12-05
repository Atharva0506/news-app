from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from app.models.user import User
from app.tests.conftest import API, register_and_login


async def _set(db, email, **values):
    await db.execute(update(User).where(User.email == email).values(**values))
    await db.commit()


async def test_expired_pro_is_downgraded(client, db):
    email, headers = await register_and_login(client)
    past = datetime.now(timezone.utc) - timedelta(days=1)
    await _set(db, email, plan_type="pro", is_premium=True, premium_expiry=past)

    me = (await client.get(f"{API}/auth/me", headers=headers)).json()
    assert me["plan_type"] == "free"
    assert me["is_premium"] is False


async def test_active_pro_stays_pro(client, db):
    email, headers = await register_and_login(client)
    future = datetime.now(timezone.utc) + timedelta(days=10)
    await _set(db, email, plan_type="pro", is_premium=True, premium_expiry=future)

    me = (await client.get(f"{API}/auth/me", headers=headers)).json()
    assert me["plan_type"] == "pro"


async def test_active_pro_cannot_open_a_second_intent(client, db):
    """Used to 500: compared an aware premium_expiry with naive utcnow()."""
    email, headers = await register_and_login(client)
    future = datetime.now(timezone.utc) + timedelta(days=10)
    await _set(db, email, plan_type="pro", is_premium=True, premium_expiry=future)

    res = await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)
    assert res.status_code == 400
