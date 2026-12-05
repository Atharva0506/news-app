import uuid

import pytest
from httpx import AsyncClient

@pytest.mark.asyncio
async def test_update_profile(client: AsyncClient):
    email = f"update_{uuid.uuid4().hex[:12]}@example.com"

    # 1. Register
    reg_data = {
        "email": email,
        "password": "password123",
        "full_name": "Old Name"
    }
    response = await client.post("/api/v1/auth/register", json=reg_data)
    assert response.status_code == 200

    # 2. Login
    login_data = {
        "username": email,
        "password": "password123"
    }
    response = await client.post("/api/v1/auth/login", data=login_data)
    assert response.status_code == 200
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Update Name
    response = await client.put("/api/v1/auth/me", json={"full_name": "New Name"}, headers=headers)
    assert response.status_code == 200
    assert response.json()["full_name"] == "New Name"

    # 4. Verify Update
    response = await client.get("/api/v1/auth/me", headers=headers)
    assert response.json()["full_name"] == "New Name"

    # 5. Update Password: the current password is required and must be right
    response = await client.put("/api/v1/auth/me", json={"password": "newpassword456"}, headers=headers)
    assert response.status_code == 400
    response = await client.put(
        "/api/v1/auth/me", json={"password": "newpassword456", "current_password": "wrong-password"}, headers=headers
    )
    assert response.status_code == 400 and response.json()["detail"] == "Current password is incorrect"
    response = await client.put("/api/v1/auth/me", json={"password": "short", "current_password": "password123"},
                                headers=headers)
    assert response.status_code == 422
    response = await client.put(
        "/api/v1/auth/me", json={"password": "newpassword456", "current_password": "password123"}, headers=headers
    )
    assert response.status_code == 200

    # 6. Login with new password
    login_data_new = {
        "username": email,
        "password": "newpassword456"
    }
    response = await client.post("/api/v1/auth/login", data=login_data_new)
    assert response.status_code == 200
