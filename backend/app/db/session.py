"""SQLAlchemy async engine + session factory.

Database URL flows from `app.config.settings`. URL normalization
(postgresql:// -> postgresql+asyncpg://) is handled in Settings's
field validator, not here.
"""
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, echo=False, pool_pre_ping=True)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncSession:
    """FastAPI dependency — yields a session per request."""
    async with async_session_factory() as session:
        yield session


@asynccontextmanager
async def get_session():
    """Async context manager for use outside FastAPI request scope (lifespan, bg tasks)."""
    async with async_session_factory() as session:
        yield session
