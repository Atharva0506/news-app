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
