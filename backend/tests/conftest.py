"""Pytest fixtures for clean per-test async client lifecycle and Windows psycopg loop."""

import asyncio
import sys
from collections.abc import AsyncIterator

import pytest_asyncio

from app.db.mongodb import close_mongo
from app.db.postgres import dispose_postgres
from app.db.redis import close_redis

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest_asyncio.fixture(autouse=True)
async def _reset_async_clients() -> AsyncIterator[None]:
    """Dispose module-level async clients before each test's event loop closes."""
    yield
    await dispose_postgres()
    close_mongo()
    await close_redis()
