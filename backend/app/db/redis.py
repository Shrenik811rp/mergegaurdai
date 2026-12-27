"""Async Redis client, Prometheus-instrumented TTL cache, and health probe."""

import asyncio
import json
from typing import Any

import redis.asyncio as aioredis
from prometheus_client import Counter

from app.core.config import Settings, get_settings

REDIS_CACHE_HITS = Counter(
    "mergeguard_redis_cache_hits_total",
    "Total number of Redis cache hits",
    ["namespace"],
)
REDIS_CACHE_MISSES = Counter(
    "mergeguard_redis_cache_misses_total",
    "Total number of Redis cache misses",
    ["namespace"],
)

_redis_client: aioredis.Redis | None = None


def init_redis(settings: Settings | None = None) -> aioredis.Redis:
    """Initialize the async Redis client."""
    global _redis_client
    cfg = settings or get_settings()
    if _redis_client is None:
        _redis_client = aioredis.from_url(  # type: ignore[no-untyped-call]
            cfg.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=cfg.healthcheck_timeout_sec,
            socket_timeout=cfg.healthcheck_timeout_sec,
        )
    return _redis_client


def get_redis_client() -> aioredis.Redis:
    """Return the active async Redis client, initializing if needed."""
    if _redis_client is None:
        return init_redis()
    return _redis_client


async def close_redis() -> None:
    """Close the async Redis client."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


class RedisCache:
    """Namespaced JSON TTL cache backed by Redis with Prometheus hit/miss counters."""

    def __init__(
        self,
        namespace: str,
        default_ttl_sec: int | None = None,
        client: aioredis.Redis | None = None,
    ) -> None:
        self._namespace = namespace
        self._default_ttl_sec = default_ttl_sec
        self._client = client

    def _get_client(self) -> aioredis.Redis:
        return self._client or get_redis_client()

    def _full_key(self, key: str) -> str:
        return f"{self._namespace}:{key}"

    async def get_json(self, key: str) -> Any | None:
        """Fetch and deserialize a JSON value, tracking Prometheus hit/miss metrics."""
        try:
            raw = await self._get_client().get(self._full_key(key))
        except (aioredis.RedisError, OSError):
            REDIS_CACHE_MISSES.labels(namespace=self._namespace).inc()
            return None
        if raw is None:
            REDIS_CACHE_MISSES.labels(namespace=self._namespace).inc()
            return None
        REDIS_CACHE_HITS.labels(namespace=self._namespace).inc()
        return json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl_sec: int | None = None) -> None:
        """Serialize and store a JSON value with configurable TTL."""
        ttl = (
            ttl_sec
            if ttl_sec is not None
            else (
                self._default_ttl_sec
                if self._default_ttl_sec is not None
                else get_settings().default_cache_ttl_sec
            )
        )
        try:
            await self._get_client().set(self._full_key(key), json.dumps(value), ex=ttl)
        except (aioredis.RedisError, OSError):
            return

    async def delete(self, key: str) -> None:
        """Delete a single cached key."""
        try:
            await self._get_client().delete(self._full_key(key))
        except (aioredis.RedisError, OSError):
            return

    async def invalidate_prefix(self, prefix: str = "") -> int:
        """Delete all keys matching namespace:prefix* and return count deleted."""
        client = self._get_client()
        pattern = f"{self._namespace}:{prefix}*"
        keys: list[str] = [k async for k in client.scan_iter(match=pattern)]
        if not keys:
            return 0
        deleted: int = await client.delete(*keys)
        return deleted


async def check_redis_health(timeout_sec: float | None = None) -> dict[str, Any]:
    """Ping Redis within timeout."""
    cfg = get_settings()
    timeout = timeout_sec if timeout_sec is not None else cfg.healthcheck_timeout_sec
    client = get_redis_client()

    try:
        pong = await asyncio.wait_for(client.ping(), timeout=timeout)
        return {"status": "healthy" if pong else "unhealthy"}
    except Exception as exc:
        return {"status": "unhealthy", "error": str(exc)}
