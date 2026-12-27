"""Async PostgreSQL + pgvector client and health probe."""

import asyncio
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def init_postgres(settings: Settings | None = None) -> AsyncEngine:
    """Initialize the async SQLAlchemy engine and session factory."""
    global _engine, _session_factory
    cfg = settings or get_settings()
    if _engine is None:
        _engine = create_async_engine(
            cfg.database_url,
            pool_pre_ping=True,
            pool_size=cfg.db_pool_size,
            max_overflow=cfg.db_max_overflow,
        )
        _session_factory = async_sessionmaker(
            bind=_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _engine


def get_postgres_engine() -> AsyncEngine:
    """Return the active async SQLAlchemy engine, initializing if needed."""
    if _engine is None:
        return init_postgres()
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the async session factory."""
    if _session_factory is None:
        init_postgres()
    assert _session_factory is not None
    return _session_factory


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def dispose_postgres() -> None:
    """Dispose the async SQLAlchemy engine pool."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def check_postgres_health(timeout_sec: float | None = None) -> dict[str, Any]:
    """Verify PostgreSQL connectivity and that the pgvector extension is installed."""
    cfg = get_settings()
    timeout = timeout_sec if timeout_sec is not None else cfg.healthcheck_timeout_sec
    engine = get_postgres_engine()

    async def _probe() -> dict[str, Any]:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            ext_result = await conn.execute(
                text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
            )
            has_vector = ext_result.scalar_one_or_none() == 1
        return {
            "status": "healthy" if has_vector else "unhealthy",
            "pgvector": "healthy" if has_vector else "missing",
        }

    try:
        return await asyncio.wait_for(_probe(), timeout=timeout)
    except Exception as exc:
        return {
            "status": "unhealthy",
            "pgvector": "unknown",
            "error": str(exc),
        }
