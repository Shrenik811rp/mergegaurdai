"""PR review orchestration and real-time Server-Sent Events (SSE) streaming endpoints."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agents.review_graph import get_compiled_review_graph
from app.api.deps import get_llm_router
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import HitlQueueItem, Review
from app.db.mongodb import get_agent_traces_collection, get_pr_diffs_collection
from app.db.postgres import get_session_factory
from app.services.llm_router import LLMRouter

router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])

_STREAM_QUEUES: dict[str, asyncio.Queue[dict[str, Any] | None]] = {}
_BACKGROUND_TASKS: set[asyncio.Task[None]] = set()
_TERMINAL_OR_PAUSED = frozenset({"paused_for_human", "completed", "rejected", "failed"})


class ReviewStartRequest(BaseModel):
    """Request payload to start a LangGraph PR review."""

    repo_url: str = Field(min_length=1)
    pr_number: int = Field(ge=1)
    model_tier: str | None = None
    use_sample_fallback: bool = True
    run_sync: bool = False


class ReviewStartResponse(BaseModel):
    """Response returned when a PR review is queued or started."""

    review_id: str
    thread_id: str
    status: str
    stream_url: str


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def _execute_review_task(
    review_id: str,
    thread_id: str,
    req: ReviewStartRequest,
    llm_router: LLMRouter,
    queue: asyncio.Queue[dict[str, Any] | None],
) -> None:
    logger = get_logger("app.api.reviews")
    settings = get_settings()
    tier = req.model_tier or settings.agent_default_review_tier

    try:
        async with get_compiled_review_graph(llm_router=llm_router) as graph:
            async for chunk in graph.astream(
                {
                    "review_id": review_id,
                    "thread_id": thread_id,
                    "repo_url": req.repo_url,
                    "pr_number": req.pr_number,
                    "model_tier": tier,
                    "use_sample_fallback": req.use_sample_fallback,
                },
                config={"configurable": {"thread_id": thread_id}},
                stream_mode="updates",
            ):
                if "__interrupt__" in chunk:
                    await queue.put(
                        {
                            "event": "hitl_paused",
                            "data": {
                                "review_id": review_id,
                                "thread_id": thread_id,
                                "status": "paused_for_human",
                            },
                        }
                    )
                    continue

                for node_name, node_data in chunk.items():
                    await queue.put(
                        {
                            "event": "node_update",
                            "data": {
                                "review_id": review_id,
                                "node": node_name,
                                "hallucination_flags": (
                                    node_data.get("hallucination_flags")
                                    if isinstance(node_data, dict)
                                    else None
                                ),
                            },
                        }
                    )
    except Exception as exc:
        logger.error("review_stream_execution_failed", review_id=review_id, error=str(exc))
        factory = get_session_factory()
        async with factory() as session, session.begin():
            review = await session.get(Review, uuid.UUID(review_id))
            if review is not None:
                review.status = "failed"
        await queue.put(
            {
                "event": "error",
                "data": {"review_id": review_id, "error": str(exc)},
            }
        )
    finally:
        await queue.put(None)


@router.post("/start", response_model=ReviewStartResponse, status_code=status.HTTP_202_ACCEPTED)
async def start_review(
    req: ReviewStartRequest,
    llm_router: LLMRouter = Depends(get_llm_router),  # noqa: B008
) -> ReviewStartResponse:
    """Create a Review record and launch the LangGraph PR review workflow."""
    settings = get_settings()
    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    tier = req.model_tier or settings.agent_default_review_tier

    factory = get_session_factory()
    async with factory() as session, session.begin():
        session.add(
            Review(
                id=uuid.UUID(review_id),
                repo_url=req.repo_url,
                pr_number=req.pr_number,
                status="queued",
                model_tier=tier,
            )
        )

    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    _STREAM_QUEUES[review_id] = queue

    if req.run_sync:
        await _execute_review_task(review_id, thread_id, req, llm_router, queue)
        async with factory() as session:
            row = await session.get(Review, uuid.UUID(review_id))
            current_status = row.status if row else "paused_for_human"
    else:
        task = asyncio.create_task(
            _execute_review_task(review_id, thread_id, req, llm_router, queue)
        )
        _BACKGROUND_TASKS.add(task)
        task.add_done_callback(_BACKGROUND_TASKS.discard)
        current_status = "queued"

    return ReviewStartResponse(
        review_id=review_id,
        thread_id=thread_id,
        status=current_status,
        stream_url=f"/api/v1/reviews/{review_id}/stream",
    )


@router.get("")
async def list_reviews(
    review_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """List recent PR reviews from Postgres."""
    factory = get_session_factory()
    async with factory() as session:
        stmt = select(Review).order_by(Review.created_at.desc()).limit(limit)
        if review_status:
            stmt = stmt.where(Review.status == review_status)
        rows = list((await session.execute(stmt)).scalars().all())

    return {
        "count": len(rows),
        "reviews": [
            {
                "review_id": str(r.id),
                "repo_url": r.repo_url,
                "pr_number": r.pr_number,
                "status": r.status,
                "model_tier": r.model_tier,
                "resolved_model_id": r.resolved_model_id,
                "total_findings": r.total_findings,
                "hallucination_flags": r.hallucination_flags,
                "latency_ms": r.latency_ms,
                "estimated_cost_usd": r.estimated_cost_usd,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/{review_id}")
async def get_review_detail(review_id: str) -> dict[str, Any]:
    """Return full review detail joining Postgres Review, HitlQueueItem, and MongoDB docs."""
    try:
        review_uuid = uuid.UUID(review_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Review not found") from exc

    factory = get_session_factory()
    async with factory() as session:
        review = await session.get(Review, review_uuid)
        if review is None:
            raise HTTPException(status_code=404, detail="Review not found")
        hitl_items = list(
            (
                await session.execute(
                    select(HitlQueueItem).where(HitlQueueItem.review_id == review_uuid)
                )
            )
            .scalars()
            .all()
        )

    diff_doc = await get_pr_diffs_collection().find_one({"review_id": review_id})
    trace_doc = await get_agent_traces_collection().find_one({"review_id": review_id})

    if diff_doc:
        diff_doc["_id"] = str(diff_doc["_id"])
    if trace_doc:
        trace_doc["_id"] = str(trace_doc["_id"])

    return {
        "review": {
            "review_id": str(review.id),
            "repo_url": review.repo_url,
            "pr_number": review.pr_number,
            "status": review.status,
            "model_tier": review.model_tier,
            "resolved_model_id": review.resolved_model_id,
            "total_findings": review.total_findings,
            "hallucination_flags": review.hallucination_flags,
            "latency_ms": review.latency_ms,
            "estimated_cost_usd": review.estimated_cost_usd,
            "created_at": review.created_at.isoformat(),
        },
        "hitl_items": [
            {
                "hitl_item_id": str(h.id),
                "thread_id": h.thread_id,
                "status": h.status,
                "reviewer_note": h.reviewer_note,
                "decided_at": h.decided_at.isoformat() if h.decided_at else None,
            }
            for h in hitl_items
        ],
        "pr_diff": diff_doc,
        "agent_trace": trace_doc,
    }


@router.get("/{review_id}/stream")
async def stream_review_events(review_id: str) -> StreamingResponse:
    """Stream real-time LangGraph node updates over Server-Sent Events (SSE)."""
    try:
        review_uuid = uuid.UUID(review_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Review not found") from exc

    factory = get_session_factory()
    async with factory() as session:
        review = await session.get(Review, review_uuid)
        if review is None:
            raise HTTPException(status_code=404, detail="Review not found")
        current_status = review.status

    keepalive_sec = get_settings().sse_keepalive_interval_sec

    async def _event_generator() -> AsyncIterator[str]:
        queue = _STREAM_QUEUES.get(review_id)
        if queue is None or (queue.empty() and current_status in _TERMINAL_OR_PAUSED):
            event_name = (
                "hitl_paused"
                if current_status == "paused_for_human"
                else ("error" if current_status == "failed" else "completed")
            )
            payload: dict[str, Any] = {"review_id": review_id, "status": current_status}
            if current_status == "failed":
                payload["error"] = "Review execution failed"
            yield _format_sse(event_name, payload)
            return

        try:
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=keepalive_sec)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue

                if msg is None:
                    break
                yield _format_sse(str(msg["event"]), dict(msg["data"]))
        finally:
            _STREAM_QUEUES.pop(review_id, None)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
