"""Async MongoDB (Motor) client, collection accessors, indexes, and health probe."""

import asyncio
from typing import Any

from motor.motor_asyncio import (
    AsyncIOMotorClient,
    AsyncIOMotorCollection,
    AsyncIOMotorDatabase,
)
from pymongo import ASCENDING, DESCENDING

from app.core.config import Settings, get_settings

COLLECTION_PR_DIFFS = "pr_diffs"
COLLECTION_RAW_DOCS = "raw_docs"
COLLECTION_PROMPT_TEMPLATES = "prompt_templates"
COLLECTION_AGENT_TRACES = "agent_traces"
COLLECTION_AUDIT_LOGS = "audit_logs"

ALL_COLLECTIONS: tuple[str, ...] = (
    COLLECTION_PR_DIFFS,
    COLLECTION_RAW_DOCS,
    COLLECTION_PROMPT_TEMPLATES,
    COLLECTION_AGENT_TRACES,
    COLLECTION_AUDIT_LOGS,
)

_mongo_client: AsyncIOMotorClient[dict[str, Any]] | None = None


def init_mongo(settings: Settings | None = None) -> AsyncIOMotorClient[dict[str, Any]]:
    """Initialize the async Motor MongoDB client."""
    global _mongo_client
    cfg = settings or get_settings()
    if _mongo_client is None:
        timeout_ms = int(cfg.healthcheck_timeout_sec * 1000)
        _mongo_client = AsyncIOMotorClient(
            cfg.mongodb_url,
            serverSelectionTimeoutMS=timeout_ms,
            connectTimeoutMS=timeout_ms,
        )
    return _mongo_client


def get_mongo_client() -> AsyncIOMotorClient[dict[str, Any]]:
    """Return the active Motor client, initializing if needed."""
    if _mongo_client is None:
        return init_mongo()
    return _mongo_client


def get_mongo_db(settings: Settings | None = None) -> AsyncIOMotorDatabase[dict[str, Any]]:
    """Return the configured MongoDB database handle."""
    cfg = settings or get_settings()
    return get_mongo_client()[cfg.mongo_db]


def get_collection(
    name: str, settings: Settings | None = None
) -> AsyncIOMotorCollection[dict[str, Any]]:
    """Return a typed Motor collection handle by name."""
    return get_mongo_db(settings)[name]


def get_pr_diffs_collection(
    settings: Settings | None = None,
) -> AsyncIOMotorCollection[dict[str, Any]]:
    """Return the pr_diffs collection."""
    return get_collection(COLLECTION_PR_DIFFS, settings)


def get_raw_docs_collection(
    settings: Settings | None = None,
) -> AsyncIOMotorCollection[dict[str, Any]]:
    """Return the raw_docs collection."""
    return get_collection(COLLECTION_RAW_DOCS, settings)


def get_prompt_templates_collection(
    settings: Settings | None = None,
) -> AsyncIOMotorCollection[dict[str, Any]]:
    """Return the prompt_templates collection."""
    return get_collection(COLLECTION_PROMPT_TEMPLATES, settings)


def get_agent_traces_collection(
    settings: Settings | None = None,
) -> AsyncIOMotorCollection[dict[str, Any]]:
    """Return the agent_traces collection."""
    return get_collection(COLLECTION_AGENT_TRACES, settings)


def get_audit_logs_collection(
    settings: Settings | None = None,
) -> AsyncIOMotorCollection[dict[str, Any]]:
    """Return the audit_logs collection."""
    return get_collection(COLLECTION_AUDIT_LOGS, settings)


async def ensure_mongo_indexes(settings: Settings | None = None) -> None:
    """Create idempotent indexes across all 5 MergeGuard MongoDB collections."""
    await get_pr_diffs_collection(settings).create_index(
        [("repo_url", ASCENDING), ("pr_number", ASCENDING)]
    )
    await get_raw_docs_collection(settings).create_index([("doc_key", ASCENDING)])
    await get_prompt_templates_collection(settings).create_index(
        [("name", ASCENDING), ("version", ASCENDING)], unique=True
    )
    await get_agent_traces_collection(settings).create_index(
        [("review_id", ASCENDING), ("created_at", DESCENDING)]
    )
    await get_audit_logs_collection(settings).create_index(
        [("review_id", ASCENDING), ("created_at", DESCENDING)]
    )


def close_mongo() -> None:
    """Close the Motor client."""
    global _mongo_client
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None


async def check_mongo_health(timeout_sec: float | None = None) -> dict[str, Any]:
    """Ping MongoDB admin database within timeout."""
    cfg = get_settings()
    timeout = timeout_sec if timeout_sec is not None else cfg.healthcheck_timeout_sec
    client = get_mongo_client()

    try:
        result = await asyncio.wait_for(client.admin.command("ping"), timeout=timeout)
        is_ok = result.get("ok") == 1.0 or result.get("ok") == 1
        return {"status": "healthy" if is_ok else "unhealthy"}
    except Exception as exc:
        return {"status": "unhealthy", "error": str(exc)}
