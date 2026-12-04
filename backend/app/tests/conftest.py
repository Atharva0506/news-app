import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import NullPool

from app.main import app
from app.api.deps import get_db
from app.core.config import settings
from app.core.rate_limit import limiter
from app.services.providers import ArticleResult
from app.services.providers.aggregator import news_aggregator

API = settings.API_V1_STR


def _assert_test_database(url: str) -> None:
    """Tests write real rows: refuse to run against anything but a *_test database."""
    db_name = make_url(url).database or ""
    if not db_name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run tests against database '{db_name}'. "
            "Point POSTGRES_DB at a database whose name ends in '_test'."
        )


@pytest.fixture(scope="session")
async def test_engine():
    url = settings.SQLALCHEMY_DATABASE_URI
    _assert_test_database(url)
    engine = create_async_engine(url, echo=False, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    async_session = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
        await session.rollback()


@pytest.fixture
async def db(session: AsyncSession) -> AsyncSession:
    """Alias used by older tests."""
    return session


@pytest.fixture
async def client(session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db():
        yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _no_rate_limits():
    """Every test client shares one IP; per-IP limits would make tests order-dependent."""
    limiter.enabled = False
    yield
    limiter.enabled = True


FAKE_ARTICLES = [
    ArticleResult(
        title=f"Test headline {i}",
        url=f"https://example.com/news/{i}",
        description=f"Test description {i}",
        published_at=datetime(2026, 1, 1, 12, i, tzinfo=timezone.utc),
        source_name="Example",
        source_domain="example.com",
        category="technology",
        tags=["technology"],
    )
    for i in range(5)
]


@pytest.fixture(autouse=True)
def _offline_news(monkeypatch):
    """Tests never call real RSS feeds."""

    async def fake_fetch_feed(*args, **kwargs):
        return list(FAKE_ARTICLES)

    monkeypatch.setattr(news_aggregator, "fetch_feed", fake_fetch_feed)


async def register_and_login(client: AsyncClient, password: str = "password123") -> tuple[str, dict]:
    """Create a fresh user and return (email, auth headers)."""
    email = f"user_{uuid.uuid4().hex[:12]}@example.com"
    res = await client.post(f"{API}/auth/register", json={"email": email, "password": password, "full_name": "Test"})
    assert res.status_code == 200, res.text
    res = await client.post(f"{API}/auth/login", data={"username": email, "password": password})
    assert res.status_code == 200, res.text
    return email, {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    """Tests never call real LLM providers; tests that need a model patch in a fake."""
    from app.services.ai_agents.llm_manager import llm_manager

    def blocked(*args, **kwargs):
        raise RuntimeError("Real LLM calls are disabled in tests")

    monkeypatch.setattr(llm_manager, "get_llm", blocked)


async def set_plan(session: AsyncSession, email: str, plan: str) -> None:
    """Move a test user to another plan (signup always starts a trial)."""
    from sqlalchemy import update
    from app.models.user import User

    await session.execute(
        update(User).where(User.email == email).values(plan_type=plan, is_premium=(plan != "free"))
    )
    await session.commit()
