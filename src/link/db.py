from functools import lru_cache

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from link.settings import get_settings


def _engine_kwargs(url: str) -> dict:
    kwargs = {"pool_pre_ping": True}
    parsed = make_url(url)
    backend = parsed.get_backend_name()

    if backend == "postgresql":
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 5
    elif backend == "sqlite":
        kwargs["connect_args"] = {"check_same_thread": False}
        if parsed.database in (None, "", ":memory:"):
            kwargs["poolclass"] = StaticPool

    return kwargs


@lru_cache
def get_engine():
    url = get_settings().require_database_url()
    return create_async_engine(url, **_engine_kwargs(url))


@lru_cache
def get_sessionmaker():
    return async_sessionmaker(get_engine(), expire_on_commit=False, autoflush=False)


async def get_session():
    async with get_sessionmaker()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
