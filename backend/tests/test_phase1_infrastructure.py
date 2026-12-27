"""Phase 1 infrastructure, dynamic config, and health probe tests."""

import httpx
import pytest

from app.core.config import Settings
from app.main import app


def test_dynamic_config_builds_urls_from_atomic_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify computed DB/cache URLs react immediately to atomic env var overrides."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)

    monkeypatch.setenv("POSTGRES_HOST", "pg-internal.cluster")
    monkeypatch.setenv("POSTGRES_PORT", "5439")
    monkeypatch.setenv("MONGO_HOST", "mongo-internal.cluster")
    monkeypatch.setenv("REDIS_HOST", "redis-internal.cluster")

    cfg = Settings(_env_file=None)
    assert "pg-internal.cluster:5439" in cfg.database_url
    assert cfg.database_url.startswith("postgresql+asyncpg://")
    assert cfg.mongodb_url.startswith("mongodb://mongo-internal.cluster:")
    assert cfg.redis_url.startswith("redis://redis-internal.cluster:")


async def test_health_live_endpoint_and_request_id() -> None:
    """Verify /health/live returns 200 and echoes/generates X-Request-ID."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp_auto = await client.get("/health/live")
        assert resp_auto.status_code == 200
        assert resp_auto.json() == {"status": "alive"}
        assert "X-Request-ID" in resp_auto.headers
        assert resp_auto.headers["X-Request-ID"]

        resp_echo = await client.get(
            "/health/live", headers={"X-Request-ID": "req-custom-123"}
        )
        assert resp_echo.status_code == 200
        assert resp_echo.headers["X-Request-ID"] == "req-custom-123"


async def test_health_ready_against_live_docker_stack() -> None:
    """Verify /health/ready reports 200 and healthy for Postgres, pgvector, MongoDB, and Redis."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/health/ready")

    assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.text}"
    body = resp.json()
    assert body["status"] == "ready"
    deps = body["dependencies"]
    assert deps["postgres"]["status"] == "healthy"
    assert deps["postgres"]["pgvector"] == "healthy"
    assert deps["mongodb"]["status"] == "healthy"
    assert deps["redis"]["status"] == "healthy"


async def test_health_ready_returns_503_on_dependency_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify /health/ready degrades gracefully with HTTP 503 when a dependency fails."""

    async def _failing_redis(timeout_sec: float | None = None) -> dict[str, str]:
        return {"status": "unhealthy", "error": "simulated connection refused"}

    monkeypatch.setattr("app.api.health.check_redis_health", _failing_redis)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/health/ready")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["dependencies"]["redis"]["status"] == "unhealthy"
