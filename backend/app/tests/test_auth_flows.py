"""Sign-up, e-mail verification and password reset, end to end through the API."""
import uuid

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
