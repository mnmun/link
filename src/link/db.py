from functools import lru_cache

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from link.settings import get_settings


def _engine_kwargs(url: str) -> dict:
    kwargs = {"pool_pre_ping": True}

    if make_url(url).get_backend_name() == "postgresql":
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 5

    return kwargs


@lru_cache
def get_engine():
    url = get_settings().database_url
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
