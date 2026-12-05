"""Refresh tokens travel in the request body and are never accepted as access tokens."""
import pytest

from app.tests.conftest import API


async def _tokens(client):
    import uuid
    email = f"user_{uuid.uuid4().hex[:12]}@example.com"
    await client.post(f"{API}/auth/register", json={"email": email, "password": "password123", "full_name": "T"})
    res = await client.post(f"{API}/auth/login", data={"username": email, "password": "password123"})
    return res.json()


async def test_refresh_with_token_in_body(client):
    tokens = await _tokens(client)
    res = await client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert res.status_code == 200
    assert res.json()["access_token"] and res.json()["refresh_token"]


async def test_query_parameter_still_works_for_old_clients(client):
    tokens = await _tokens(client)
    res = await client.post(f"{API}/auth/refresh", params={"refresh_token": tokens["refresh_token"]})
    assert res.status_code == 200


async def test_refresh_needs_a_token(client):
    assert (await client.post(f"{API}/auth/refresh", json={})).status_code == 422


async def test_access_token_cannot_be_used_to_refresh(client):
    tokens = await _tokens(client)
    res = await client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert res.status_code == 401


@pytest.mark.parametrize("token", ["not-a-jwt", "a.b.c"])
async def test_malformed_refresh_token_gets_401(client, token):
    res = await client.post(f"{API}/auth/refresh", json={"refresh_token": token})
    assert res.status_code == 401 and res.json()["detail"] == "Invalid refresh token"


async def test_refresh_token_is_not_an_access_token(client):
    tokens = await _tokens(client)
    headers = {"Authorization": f"Bearer {tokens['refresh_token']}"}
    assert (await client.get(f"{API}/auth/me", headers=headers)).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})).status_code == 200


async def test_expired_or_invalid_access_token_gets_401_so_the_client_refreshes(client):
    from datetime import timedelta
    from app.core import security

    expired = security.create_access_token("00000000-0000-0000-0000-000000000000", expires_delta=timedelta(minutes=-1))
    for token in (expired, "not-a-jwt"):
        res = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 401
        assert res.headers["www-authenticate"] == "Bearer"
