"""Liveness and readiness health probe endpoints."""

import asyncio
from typing import Any

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.db.mongodb import check_mongo_health
from app.db.postgres import check_postgres_health
from app.db.redis import check_redis_health, get_redis_client

router = APIRouter(prefix="/health", tags=["health"])


async def check_model_registry_health(timeout_sec: float | None = None) -> dict[str, Any]:
    """Verify the model registry can read state from Redis and inspect configured providers."""
    cfg = get_settings()
    timeout = timeout_sec if timeout_sec is not None else cfg.healthcheck_timeout_sec
    redis = get_redis_client()

    try:
        cached = await asyncio.wait_for(
            redis.get(cfg.model_registry_cache_key),
            timeout=timeout,
        )
        providers = cfg.configured_providers()
        if not providers:
            return {
                "status": "healthy",
                "note": "no_external_keys_configured",
                "cached_snapshot": bool(cached),
            }
        return {
            "status": "healthy",
            "configured_providers": providers,
            "cached_snapshot": bool(cached),
        }
    except Exception as exc:
        return {"status": "unhealthy", "error": str(exc)}


@router.get("/live", status_code=status.HTTP_200_OK)
async def health_live() -> dict[str, str]:
    """Fast process liveness probe with zero external I/O."""
    return {"status": "alive"}


@router.get("/ready")
async def health_ready() -> JSONResponse:
    """Verify PostgreSQL (with pgvector), MongoDB, Redis, and Model Registry readiness."""
    timeout = get_settings().healthcheck_timeout_sec + 0.5

    async def _safe_check(coro: Any) -> dict[str, Any]:
        try:
            result: dict[str, Any] = await asyncio.wait_for(coro, timeout=timeout)
            return result
        except Exception as exc:
            return {"status": "unhealthy", "error": str(exc)}

    pg_status, mongo_status, redis_status, registry_status = await asyncio.gather(
        _safe_check(check_postgres_health()),
        _safe_check(check_mongo_health()),
        _safe_check(check_redis_health()),
        _safe_check(check_model_registry_health()),
    )

    all_healthy = (
        pg_status.get("status") == "healthy"
        and pg_status.get("pgvector") == "healthy"
        and mongo_status.get("status") == "healthy"
        and redis_status.get("status") == "healthy"
        and registry_status.get("status") == "healthy"
    )

    payload: dict[str, Any] = {
        "status": "ready" if all_healthy else "degraded",
        "dependencies": {
            "postgres": pg_status,
            "mongodb": mongo_status,
            "redis": redis_status,
            "model_registry": registry_status,
            "github": {"auth_mode": get_settings().github_auth_mode()},
        },
    }
    code = status.HTTP_200_OK if all_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=code, content=payload)
