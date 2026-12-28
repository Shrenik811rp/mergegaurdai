"""3-in-1 Analytics endpoints: Engineering BI, AI Evals, and Infra & Cost Ops."""

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from prometheus_client import Counter
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.models import EvalRun, HitlQueueItem, Review
from app.db.mongodb import check_mongo_health
from app.db.postgres import check_postgres_health, get_session_factory
from app.db.redis import (
    REDIS_CACHE_HITS,
    REDIS_CACHE_MISSES,
    check_redis_health,
    get_redis_client,
)
from app.services.model_discovery import ModelCatalogSnapshot

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


def _sum_prometheus_counter(counter: Counter) -> int:
    total = 0.0
    for metric in counter.collect():
        for sample in metric.samples:
            if sample.name.endswith("_total"):
                total += float(sample.value)
    return int(total)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = int(round((pct / 100.0) * (len(sorted_vals) - 1)))
    return round(sorted_vals[max(0, min(idx, len(sorted_vals) - 1))], 2)


@router.get("/bi")
async def get_engineering_bi(
    lookback_days: int | None = Query(default=None, ge=1, le=365),
) -> dict[str, Any]:
    """Engineering BI metrics: review volume, status breakdown, findings, and HITL rates."""
    settings = get_settings()
    days = lookback_days if lookback_days is not None else settings.analytics_default_lookback_days
    cutoff = datetime.now(UTC) - timedelta(days=days)
    factory = get_session_factory()

    async with factory() as session:
        reviews = list(
            (
                await session.execute(
                    select(Review).where(Review.created_at >= cutoff)
                )
            )
            .scalars()
            .all()
        )
        hitl_items = list(
            (
                await session.execute(
                    select(HitlQueueItem).where(HitlQueueItem.created_at >= cutoff)
                )
            )
            .scalars()
            .all()
        )

    status_breakdown: dict[str, int] = {}
    daily_counts: dict[str, int] = {}
    latencies: list[float] = []
    total_findings = 0

    for r in reviews:
        status_breakdown[r.status] = status_breakdown.get(r.status, 0) + 1
        total_findings += int(r.total_findings or 0)
        if r.latency_ms is not None:
            latencies.append(float(r.latency_ms))
        day_key = r.created_at.date().isoformat()
        daily_counts[day_key] = daily_counts.get(day_key, 0) + 1

    approved_count = sum(1 for h in hitl_items if h.status == "approved")
    rejected_count = sum(1 for h in hitl_items if h.status == "rejected")
    decided_total = approved_count + rejected_count

    return {
        "lookback_days": days,
        "total_reviews": len(reviews),
        "status_breakdown": status_breakdown,
        "total_findings": total_findings,
        "hitl_approved": approved_count,
        "hitl_rejected": rejected_count,
        "hitl_approval_rate": round(approved_count / decided_total, 4) if decided_total else 0.0,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "daily_volume": [
            {"date": day, "count": count} for day, count in sorted(daily_counts.items())
        ],
    }


@router.get("/ai")
async def get_ai_evals_analytics() -> dict[str, Any]:
    """AI Evals & Hallucination Guard metrics aggregated from eval_runs and reviews."""
    factory = get_session_factory()
    async with factory() as session:
        eval_agg = (
            await session.execute(
                select(
                    func.count(EvalRun.id),
                    func.avg(EvalRun.faithfulness_score),
                    func.avg(EvalRun.context_precision),
                    func.avg(EvalRun.hallucination_rate),
                )
            )
        ).one()
        passed_evals = (
            await session.execute(
                select(func.count(EvalRun.id)).where(EvalRun.passed.is_(True))
            )
        ).scalar_one()

        model_rows = (
            await session.execute(
                select(
                    Review.resolved_model_id,
                    func.count(Review.id),
                    func.sum(Review.hallucination_flags),
                    func.avg(Review.latency_ms),
                    func.sum(Review.estimated_cost_usd),
                )
                .group_by(Review.resolved_model_id)
                .order_by(func.count(Review.id).desc())
            )
        ).all()

    total_evals = int(eval_agg[0] or 0)
    return {
        "eval_summary": {
            "total_runs": total_evals,
            "avg_faithfulness": round(float(eval_agg[1] or 0.0), 4),
            "avg_context_precision": round(float(eval_agg[2] or 0.0), 4),
            "avg_hallucination_rate": round(float(eval_agg[3] or 0.0), 4),
            "pass_rate": round(passed_evals / total_evals, 4) if total_evals else 0.0,
        },
        "per_model_breakdown": [
            {
                "resolved_model_id": row[0] or "unresolved",
                "review_count": int(row[1] or 0),
                "total_hallucination_flags": int(row[2] or 0),
                "avg_latency_ms": round(float(row[3] or 0.0), 2),
                "total_estimated_cost_usd": round(float(row[4] or 0.0), 6),
            }
            for row in model_rows
        ],
    }


@router.get("/infra")
async def get_infra_ops_analytics() -> dict[str, Any]:
    """Infra, Redis cache hit ratio, P50/P95 latency, LLM spend, and tier mapping."""
    settings = get_settings()
    hits = _sum_prometheus_counter(REDIS_CACHE_HITS)
    misses = _sum_prometheus_counter(REDIS_CACHE_MISSES)
    total_cache = hits + misses

    factory = get_session_factory()
    async with factory() as session:
        latencies = sorted(
            float(val)
            for val in (
                await session.execute(
                    select(Review.latency_ms).where(Review.latency_ms.is_not(None))
                )
            )
            .scalars()
            .all()
            if val is not None
        )
        total_spend = (
            await session.execute(select(func.sum(Review.estimated_cost_usd)))
        ).scalar_one()

    cached_tiers: dict[str, Any] = {}
    github_rate_limit_active = False
    try:
        redis = get_redis_client()
        raw = await redis.get(settings.model_registry_cache_key)
        if raw:
            snap = ModelCatalogSnapshot.model_validate_json(raw)
            cached_tiers = {k: v.model_dump() for k, v in snap.tiers.items()}
        rl_raw = await redis.get("github:rate_limit:until")
        if rl_raw:
            rl_data = json.loads(rl_raw)
            if isinstance(rl_data, dict) and float(rl_data.get("until", 0)) > time.time():
                github_rate_limit_active = True
    except Exception:
        cached_tiers = {}

    pg_health, mongo_health, redis_health = await asyncio.gather(
        check_postgres_health(),
        check_mongo_health(),
        check_redis_health(),
    )

    return {
        "cache": {
            "hits": hits,
            "misses": misses,
            "hit_ratio": round(hits / total_cache, 4) if total_cache else 0.0,
        },
        "latency": {
            "p50_ms": _percentile(latencies, 50.0),
            "p95_ms": _percentile(latencies, 95.0),
            "sample_count": len(latencies),
        },
        "total_estimated_cost_usd": round(float(total_spend or 0.0), 6),
        "active_tiers": cached_tiers,
        "github": {
            "auth_mode": settings.github_auth_mode(),
            "rate_limit_active": github_rate_limit_active,
        },
        "dependencies": {
            "postgres": pg_health,
            "mongodb": mongo_health,
            "redis": redis_health,
        },
    }
