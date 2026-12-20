import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from link import ratelimit, security, db
from link.settings import get_settings
from link.app import create_app
from link.db import get_session
from link.models.token import Token
from link.models.base import Base


@pytest.fixture
async def env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("SECRET_KEY", "secret")
    monkeypatch.setenv("BASE_URL", "http://url")
    monkeypatch.setenv("HTTPS_ONLY", "false")
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", security.hash_password("password"))

    get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    ratelimit.reset()

    engine = db.get_engine()
    maker = db.get_sessionmaker()
    app = create_app()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://url") as client:
        yield client, maker, get_settings()

    await engine.dispose()

    get_settings.cache_clear()
    db.get_sessionmaker.cache_clear()
    db.get_engine.cache_clear()
    ratelimit.reset()


async def add_token(maker, name="t"):
    raw, digest = security.new_token()

    async with maker() as session:
        token = Token(name=name, hash=digest)

        session.add(token)

        await session.commit()
        await session.refresh(token)

        return token.id, raw


def admin_cookie(client, csrf="csrf"):
    value = security.make_admin_session_cookie(csrf=csrf)
    client.cookies.set(get_settings().session_cookie_name, value)


def token_bearer(raw: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {raw}"}
