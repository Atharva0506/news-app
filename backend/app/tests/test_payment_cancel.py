from app.tests.conftest import API, register_and_login


async def test_cancel_marks_intent_cancelled(client):
    _, headers = await register_and_login(client)
    intent = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()
    res = await client.post(f"{API}/payments/cancel", json={"payment_id": intent["payment_id"]}, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "cancelled"


async def test_cancelled_intent_cannot_be_verified(client):
    _, headers = await register_and_login(client)
    intent = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()
    await client.post(f"{API}/payments/cancel", json={"payment_id": intent["payment_id"]}, headers=headers)
    res = await client.post(
        f"{API}/payments/verify",
        json={"payment_id": intent["payment_id"], "transaction_signature": intent["reference"]},
        headers=headers,
    )
    assert res.status_code == 409
