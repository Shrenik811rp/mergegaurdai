"""Pytest fixtures and repo-root path setup for MCP server tests."""

import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest_asyncio

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.db.mongodb import close_mongo
from app.db.postgres import dispose_postgres
from app.db.redis import close_redis


@pytest_asyncio.fixture(autouse=True)
async def _reset_async_clients() -> AsyncIterator[None]:
    """Dispose module-level async clients before each test's event loop closes."""
    yield
    await dispose_postgres()
    close_mongo()
    await close_redis()
