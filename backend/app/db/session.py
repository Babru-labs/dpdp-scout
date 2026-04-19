import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv()

_raw_url = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/dpdp_scout",
)
# Normalise plain postgresql:// URLs produced by some tooling (e.g. Heroku)
DATABASE_URL = (
    _raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if _raw_url.startswith("postgresql://")
    else _raw_url
)

engine = create_async_engine(DATABASE_URL, echo=False, pool_pre_ping=True)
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
