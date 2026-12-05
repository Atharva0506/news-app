"""/health answers 503 when the database is unreachable, so monitors notice."""
from app.db import session as db_session


async def test_health_ok(client):
    res = await client.get("/health")
    assert res.status_code == 200
    assert res.json()["services"]["database"] == "connected"


async def test_health_is_503_without_database(client, monkeypatch):
    class Broken:
        async def __aenter__(self):
            raise ConnectionError("database down")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(db_session, "AsyncSessionLocal", lambda: Broken())
    res = await client.get("/health")
    assert res.status_code == 503
    assert res.json()["status"] == "unhealthy"
    assert res.json()["services"]["database"] == "unavailable"
