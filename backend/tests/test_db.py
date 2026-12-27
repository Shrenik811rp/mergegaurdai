"""Phase 2 reconciliation tests: PostgreSQL ORM + pgvector, MongoDB, RedisCache, CI & hooks."""

import json
import uuid
from pathlib import Path

import httpx
import redis.asyncio as aioredis
import yaml  # type: ignore[import-untyped]
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import DocChunk, EvalRun, HitlQueueItem, Review
from app.db.mongodb import (
    ALL_COLLECTIONS,
    ensure_mongo_indexes,
    get_collection,
)
from app.db.postgres import get_session_factory
from app.db.redis import REDIS_CACHE_HITS, REDIS_CACHE_MISSES, RedisCache
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]


async def test_postgres_core_tables_crud_and_vector_insert() -> None:
    """Verify Review, HitlQueueItem, EvalRun, and DocChunk (with Vector) CRUD in Postgres."""
    settings = get_settings()
    factory = get_session_factory()
    review_id = uuid.uuid4()
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    chunk_id = uuid.uuid4()
    eval_id = uuid.uuid4()

    async with factory() as session:
        review = Review(
            id=review_id,
            repo_url="https://github.com/mergeguard/sample-repo",
            pr_number=42,
            status="paused_for_human",
            model_tier="tier:lightweight",
            resolved_model_id="test/model-lite",
        )
        hitl = HitlQueueItem(
            review_id=review_id,
            thread_id=thread_id,
            status="pending",
        )
        eval_run = EvalRun(
            id=eval_id,
            review_id=review_id,
            suite_name="phase2_smoke",
            model_tier="tier:lightweight",
            faithfulness_score=0.95,
            context_precision=0.9,
            hallucination_rate=0.0,
            passed=True,
        )
        vector = [0.01] * settings.embedding_dimension
        chunk = DocChunk(
            id=chunk_id,
            doc_key="sample-repo:README.md",
            file_name="README.md",
            section_heading="Authentication",
            chunk_index=0,
            start_line=1,
            end_line=15,
            content_hash="abc123def456",
            content="All API endpoints require bearer authentication.",
            embedding=vector,
            embedding_model_id="test/embed-1",
        )
        session.add_all([review, hitl, eval_run, chunk])
        await session.commit()

    async with factory() as session:
        fetched_review = await session.get(Review, review_id)
        assert fetched_review is not None
        assert fetched_review.pr_number == 42

        fetched_hitl = (
            await session.execute(
                select(HitlQueueItem).where(HitlQueueItem.thread_id == thread_id)
            )
        ).scalar_one()
        assert fetched_hitl.status == "pending"

        fetched_chunk = await session.get(DocChunk, chunk_id)
        assert fetched_chunk is not None
        assert len(fetched_chunk.embedding) == settings.embedding_dimension

        # Cleanup
        await session.delete(fetched_chunk)
        fetched_eval = await session.get(EvalRun, eval_id)
        if fetched_eval is not None:
            await session.delete(fetched_eval)
        await session.delete(fetched_review)
        await session.commit()


async def test_mongodb_collections_insert_and_query() -> None:
    """Verify all 5 MongoDB collections support index creation, insert, query, and cleanup."""
    await ensure_mongo_indexes()
    marker = f"test-{uuid.uuid4().hex[:10]}"

    for name in ALL_COLLECTIONS:
        coll = get_collection(name)
        doc: dict[str, object] = {
            "marker": marker,
            "repo_url": "https://github.com/mergeguard/sample",
            "pr_number": 1,
            "doc_key": marker,
            "name": marker,
            "version": "v1",
            "review_id": marker,
            "created_at": 1,
        }
        await coll.insert_one(doc)
        found = await coll.find_one({"marker": marker})
        assert found is not None
        assert found["marker"] == marker
        await coll.delete_many({"marker": marker})


async def test_redis_cache_ttl_and_prometheus_counters() -> None:
    """Verify RedisCache tracks misses, stores with TTL, and tracks hits."""
    settings = get_settings()
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
    namespace = f"test_ns_{uuid.uuid4().hex[:8]}"
    cache = RedisCache(namespace=namespace, default_ttl_sec=60, client=redis)

    try:
        miss_before = REDIS_CACHE_MISSES.labels(namespace=namespace)._value.get()
        hit_before = REDIS_CACHE_HITS.labels(namespace=namespace)._value.get()

        assert await cache.get_json("item1") is None
        miss_after = REDIS_CACHE_MISSES.labels(namespace=namespace)._value.get()
        assert miss_after == miss_before + 1

        await cache.set_json("item1", {"ok": True, "count": 3})
        val = await cache.get_json("item1")
        assert val == {"ok": True, "count": 3}

        hit_after = REDIS_CACHE_HITS.labels(namespace=namespace)._value.get()
        assert hit_after == hit_before + 1

        deleted = await cache.invalidate_prefix("item")
        assert deleted == 1
    finally:
        await redis.aclose()


async def test_health_ready_includes_model_registry() -> None:
    """Verify /health/ready reports postgres, pgvector, mongodb, redis, and model_registry."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/health/ready")

    assert resp.status_code == 200
    deps = resp.json()["dependencies"]
    assert deps["postgres"]["status"] == "healthy"
    assert deps["postgres"]["pgvector"] == "healthy"
    assert deps["mongodb"]["status"] == "healthy"
    assert deps["redis"]["status"] == "healthy"
    assert deps["model_registry"]["status"] == "healthy"


def test_ci_workflow_and_hooks_exist_and_valid() -> None:
    """Verify .github/workflows/ci.yml and optional .antigravity/hooks.json parse cleanly."""
    ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    hooks_path = REPO_ROOT / ".antigravity" / "hooks.json"

    assert ci_path.exists()

    ci_data = yaml.safe_load(ci_path.read_text(encoding="utf-8"))
    assert "jobs" in ci_data
    assert "backend" in ci_data["jobs"]
    assert "frontend" in ci_data["jobs"]

    if hooks_path.exists():
        hooks_data = json.loads(hooks_path.read_text(encoding="utf-8"))
        assert "hooks" in hooks_data
        assert len(hooks_data["hooks"]) >= 2
