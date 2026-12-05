"""Sign-up, e-mail verification and password reset, end to end through the API."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.tests.conftest import API


def new_email(prefix="flow"):
    return f"{prefix}_{uuid.uuid4().hex[:10]}@example.com"


@pytest.mark.parametrize("password", ["", "short", "x" * 129])
async def test_sign_up_rejects_passwords_outside_the_rule(client, password):
    res = await client.post(f"{API}/auth/register", json={"email": new_email(), "password": password,
                                                          "full_name": "T"})
    assert res.status_code == 422


@pytest.fixture
def rate_limits_on():
    from app.core.rate_limit import limiter

    limiter.reset()
    limiter.enabled = True
    yield
    limiter.enabled = False
    limiter.reset()


async def test_forgot_password_is_rate_limited(client, monkeypatch, rate_limits_on):
    from app.core.config import settings
    from app.core.email import EmailService

    monkeypatch.setattr(settings, "ENABLE_FORGOT_PASSWORD", True)
    sent = []
    monkeypatch.setattr(EmailService, "send_password_reset_email", staticmethod(lambda *a: sent.append(a)))
    codes = [
        (await client.post(f"{API}/auth/forgot-password", json={"email": new_email()})).status_code
        for _ in range(5)
    ]
    assert codes == [200, 200, 200, 429, 429]


@pytest.fixture
def mailbox(monkeypatch):
    """Turns both features on and captures every e-mail instead of sending it."""
    from app.core.config import settings
    from app.core.email import EmailService

    monkeypatch.setattr(settings, "ENABLE_EMAIL_VERIFICATION", True)
    monkeypatch.setattr(settings, "ENABLE_FORGOT_PASSWORD", True)
    box = {"verify": [], "reset": []}
    monkeypatch.setattr(EmailService, "send_verification_email", staticmethod(lambda to, t: box["verify"].append((to, t))))
    monkeypatch.setattr(EmailService, "send_password_reset_email", staticmethod(lambda to, t: box["reset"].append((to, t))))
    return box


async def _register(client, email, password="password123"):
    res = await client.post(f"{API}/auth/register", json={"email": email, "password": password, "full_name": "T"})
    assert res.status_code == 200, res.text
    return res.json()


async def _login(client, email, password):
    return await client.post(f"{API}/auth/login", data={"username": email, "password": password})


async def test_verification_link_works_once(client, mailbox):
    email = new_email()
    assert (await _register(client, email))["is_verified"] is False
    [(to, token)] = mailbox["verify"]
    assert to == email

    assert (await client.post(f"{API}/auth/verify-email", json={"token": token})).status_code == 200
    # Single use: the stored hash is cleared.
    assert (await client.post(f"{API}/auth/verify-email", json={"token": token})).status_code == 400


async def test_expired_verification_link_is_refused_and_a_new_one_works(client, session, mailbox):
    from sqlalchemy import update

    from app.models.user import User

    email = new_email()
    await _register(client, email)
    [(_, old_token)] = mailbox["verify"]
    await session.execute(update(User).where(User.email == email)
                          .values(verification_expires=datetime.now(timezone.utc) - timedelta(minutes=1)))
    await session.commit()

    res = await client.post(f"{API}/auth/verify-email", json={"token": old_token})
    assert res.status_code == 400 and "expired" in res.json()["detail"]

    headers = {"Authorization": f"Bearer {(await _login(client, email, 'password123')).json()['access_token']}"}
    assert (await client.post(f"{API}/auth/resend-verification", headers=headers)).status_code == 200
    new_token = mailbox["verify"][-1][1]
    assert new_token != old_token
    assert (await client.post(f"{API}/auth/verify-email", json={"token": old_token})).status_code == 400
    assert (await client.post(f"{API}/auth/verify-email", json={"token": new_token})).status_code == 200


async def test_password_reset_end_to_end(client, session, mailbox):
    from sqlalchemy import select

    from app.models.user import User

    email = new_email()
    await _register(client, email)
    res = await client.post(f"{API}/auth/forgot-password", json={"email": email})
    assert res.status_code == 200
    [(to, token)] = mailbox["reset"]
    assert to == email
    stored = (await session.execute(select(User.reset_password_token).where(User.email == email))).scalar_one()
    assert stored != token and len(stored) == 64  # only the hash is stored

    short = await client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "short"})
    assert short.status_code == 422
    res = await client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "brand-new-pass"})
    assert res.status_code == 200

    assert (await _login(client, email, "password123")).status_code == 400
    assert (await _login(client, email, "brand-new-pass")).status_code == 200
    # The link works once.
    again = await client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "another-pass1"})
    assert again.status_code == 400


async def test_expired_reset_link_is_refused(client, session, mailbox):
    from sqlalchemy import update

    from app.models.user import User

    email = new_email()
    await _register(client, email)
    await client.post(f"{API}/auth/forgot-password", json={"email": email})
    [(_, token)] = mailbox["reset"]
    await session.execute(update(User).where(User.email == email)
                          .values(reset_password_expires=datetime.now(timezone.utc) - timedelta(minutes=1)))
    await session.commit()
    res = await client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "brand-new-pass"})
    assert res.status_code == 400


async def test_forgot_password_does_not_reveal_whether_an_account_exists(client, mailbox):
    email = new_email()
    await _register(client, email)
    known = await client.post(f"{API}/auth/forgot-password", json={"email": email})
    unknown = await client.post(f"{API}/auth/forgot-password", json={"email": new_email("nobody")})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert len(mailbox["reset"]) == 1


async def test_email_addresses_are_case_insensitive(client, mailbox):
    local = f"Case_{uuid.uuid4().hex[:8]}"
    user = await _register(client, f"{local}@Example.com")
    assert user["email"] == f"{local.lower()}@example.com"

    dup = await client.post(f"{API}/auth/register", json={"email": f"{local.upper()}@EXAMPLE.COM",
                                                         "password": "password123", "full_name": "T"})
    assert dup.status_code == 400
    assert (await _login(client, f"  {local.upper()}@example.com ", "password123")).status_code == 200
    await client.post(f"{API}/auth/forgot-password", json={"email": f"{local.upper()}@example.com"})
    assert mailbox["reset"][-1][0] == f"{local.lower()}@example.com"
