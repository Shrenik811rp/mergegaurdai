"""Idempotent seeder for MergeGuard AI sample technical documentation."""

import asyncio
import json
from typing import Any

from app.core.config import get_settings
from app.db.mongodb import close_mongo, init_mongo
from app.db.postgres import dispose_postgres, init_postgres
from app.db.redis import close_redis, init_redis
from app.rag.ingest import DocumentIngestor

SAMPLE_DOCS: list[tuple[str, str, str]] = [
    (
        "mergeguard:README.md",
        "README.md",
        """# MergeGuard AI

## Architecture Overview
MergeGuard AI is an open-source multi-model Pull Request review and documentation-drift platform built with Python 3.11, FastAPI, PostgreSQL + pgvector, MongoDB, and Redis.

## Local Setup
1. Copy `.env.example` to `.env` and populate provider keys if desired.
2. Start core storage services with `docker compose up -d`.
3. Run Alembic migrations via `alembic -c backend/alembic.ini upgrade head`.

## Capability Tiers
Application code never hardcodes vendor model IDs. All LLM requests route through capability tiers:
- `tier:lightweight`: Lowest-cost chat + tool-calling model for RAG and quick checks.
- `tier:balanced`: Mid-to-high capability reasoning model for deep PR reviews.
- `tier:free-fallback`: Zero-cost local Ollama or free-tier fallback route.
- `tier:embedding`: Embedding model normalized to `EMBEDDING_DIMENSION`.
""",
    ),
    (
        "mergeguard:API_SPEC.md",
        "API_SPEC.md",
        """# MergeGuard AI REST API Specification

## Authentication & Headers
All API requests support an `X-Request-ID` correlation header, which is echoed in responses and bound to structured JSON logs. Protected endpoints require a valid bearer token; missing or invalid credentials return HTTP 401 with error code `ERR_AUTH_401`.

## Core Endpoints
- `GET /health/live`: Fast process liveness probe.
- `GET /health/ready`: Dependency readiness probe for Postgres, pgvector, MongoDB, Redis, and Model Registry.
- `GET /api/v1/models/available`: Lists dynamically discovered models and live pricing.
- `POST /api/v1/rag/ingest`: Idempotently ingests technical documentation.
- `POST /api/v1/rag/query`: Executes hybrid RRF retrieval and cited Q&A.

## Rate-Limit Rules
When an upstream LLM provider returns HTTP `429`, `LLMRouter` places that model in a Redis circuit-breaker cooldown (`MODEL_COOLDOWN_SEC`) and fails over to the next candidate in the tier chain.
""",
    ),
    (
        "mergeguard:SECURITY_POLICY.md",
        "SECURITY_POLICY.md",
        """# MergeGuard AI Security Policy

## Secret Scanning Rules
- Never commit `.env` files, API keys, or private keys to Git.
- All credentials in `Settings` must be wrapped in `SecretStr` and never logged.
- Static pre-checks scan diffs for hardcoded secrets before invoking LLMs.

## HITL Approval-Token Policy
No automated agent or MCP tool may post review comments to GitHub without a database-verified `hitl_approval_token` issued by a human reviewer in the HITL Approval Queue.

## Non-Root Container Rules
All production Docker images (`backend/Dockerfile`, `mcp_server/Dockerfile`) must use `python:3.11-slim` multi-stage builds and execute as a non-root user (`appuser`).
""",
    ),
]


async def seed_sample_docs(ingestor: DocumentIngestor | None = None) -> dict[str, Any]:
    """Seed sample technical docs idempotently and return status counts."""
    target_ingestor = ingestor or DocumentIngestor()
    results: list[dict[str, Any]] = []
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}

    for doc_key, file_name, content in SAMPLE_DOCS:
        res = await target_ingestor.ingest_document(
            doc_key=doc_key,
            file_name=file_name,
            content=content,
        )
        counts[res.status] += 1
        results.append(
            {
                "doc_key": res.doc_key,
                "file_name": res.file_name,
                "status": res.status,
                "chunk_count": res.chunk_count,
                "embedding_model_id": res.embedding_model_id,
            }
        )

    return {"summary": counts, "documents": results}


async def _main() -> None:
    settings = get_settings()
    init_postgres(settings)
    init_mongo(settings)
    init_redis(settings)
    try:
        report = await seed_sample_docs()
        print(json.dumps(report, indent=2))
    finally:
        await dispose_postgres()
        close_mongo()
        await close_redis()


if __name__ == "__main__":
    asyncio.run(_main())
