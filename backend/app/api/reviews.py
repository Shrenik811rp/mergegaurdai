"""PR review orchestration, local diff ingestion, and real-time SSE streaming endpoints."""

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
from app.core.logging import format_exception_for_log, get_logger, redact_secrets
from app.db.models import HitlQueueItem, Review
from app.db.mongodb import get_agent_traces_collection, get_pr_diffs_collection
from app.db.postgres import get_session_factory
from app.services.llm_router import LLMRouter

try:
    from mcp_server.tools import GitHubFetchError
except ModuleNotFoundError:  # pragma: no cover - when invoked from backend/ without repo root
    import sys
    from pathlib import Path

    _repo_root = str(Path(__file__).resolve().parents[3])
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)
    from mcp_server.tools import GitHubFetchError

router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])

_STREAM_QUEUES: dict[str, asyncio.Queue[dict[str, Any] | None]] = {}
_BACKGROUND_TASKS: set[asyncio.Task[None]] = set()
_TERMINAL_OR_PAUSED = frozenset({"paused_for_human", "completed", "rejected", "failed"})


class ReviewStartRequest(BaseModel):
    """Request payload to start a LangGraph PR or commit review."""

    repo_url: str = Field(min_length=1)
    pr_number: int = Field(default=1, ge=0)
    model_tier: str | None = None
    use_sample_fallback: bool = True
    run_sync: bool = False


class LocalReviewStartRequest(BaseModel):
    """Request payload to review an uncommitted local git diff."""

    repo_name: str = Field(min_length=1)
    branch: str = Field(default="HEAD")
    diff_text: str = Field(min_length=1)
    commit_summary: str = ""
    model_tier: str | None = None
    run_sync: bool = False


class ReviewStartResponse(BaseModel):
    """Response returned when a PR review is queued or started."""

    review_id: str
    thread_id: str
    status: str
    stream_url: str


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _count_diff_lines(diff_text: str) -> tuple[int, int]:
    added = 0
    removed = 0
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed


_NODE_ACTIVE_MESSAGES: dict[str, str] = {
    "fetch_pr_and_docs": "Fetching PR/commit metadata and unified diff from GitHub API...",
    "index_and_retrieve_rag": (
        "Querying hybrid pgvector + BM25 index for matching security & API docs..."
    ),
    "static_precheck": (
        "Running deterministic Python AST & regex security scans on changed files..."
    ),
    "llm_code_and_docs_review": (
        "Analyzing diff with live LLM + LangChain tools (up to 3 tool rounds)..."
    ),
    "hallucination_and_eval_guard": (
        "Cross-checking every LLM file path, diff line number, and doc citation..."
    ),
    "generate_fix_patch": "Synthesizing unified code-fix patch for verified findings...",
    "validate_fix_patch": (
        "Running Python AST syntax & security validation on generated patch (Reflexion)..."
    ),
    "hitl_approval_gate": (
        "Checkpointing workflow to Postgres and pausing for human verification..."
    ),
}


def _next_node_after(node_name: str, node_data: dict[str, Any]) -> str | None:
    if node_name == "fetch_pr_and_docs":
        return "index_and_retrieve_rag"
    if node_name == "index_and_retrieve_rag":
        return "static_precheck"
    if node_name == "static_precheck":
        return "llm_code_and_docs_review"
    if node_name == "llm_code_and_docs_review":
        return "hallucination_and_eval_guard"
    if node_name == "hallucination_and_eval_guard":
        return "generate_fix_patch"
    if node_name == "generate_fix_patch":
        return "validate_fix_patch"
    if node_name == "validate_fix_patch":
        passed = bool(node_data.get("patch_validation_passed", True))
        retries = int(node_data.get("patch_retry_count") or 0)
        if not passed and retries < 2:
            return "generate_fix_patch"
        return "hitl_approval_gate"
    return None


def _build_node_sse_payload(
    review_id: str, node_name: str, node_data: dict[str, Any]
) -> dict[str, Any]:
    """Build structured glass-box summary & details for each LangGraph node update."""
    details: dict[str, Any] = {}
    summary = f"Completed {node_name}"

    if node_name == "fetch_pr_and_docs":
        pr_payload = node_data.get("pr_payload") or {}
        files = pr_payload.get("files") or []
        file_names = [str(f.get("filename", "")) for f in files if f.get("filename")][:10]
        diff_text = str(pr_payload.get("diff_text", ""))
        added, removed = _count_diff_lines(diff_text)
        diff_source = str(node_data.get("diff_source") or pr_payload.get("source") or "github_api")
        fallback_reason = node_data.get("fallback_reason") or pr_payload.get("fallback_reason")
        pr_title = str(pr_payload.get("title", ""))
        details = {
            "diff_source": diff_source,
            "fallback_reason": fallback_reason,
            "pr_title": pr_title,
            "files_changed": file_names,
            "files_count": len(files),
            "lines_added": added,
            "lines_removed": removed,
        }
        if diff_source == "local_watcher":
            src_label = "Local Watcher Diff"
        elif diff_source == "sample_fallback" and fallback_reason:
            src_label = f"Demo Fallback Diff ({fallback_reason})"
        elif diff_source == "sample_fallback":
            src_label = "Demo Fallback Diff"
        else:
            src_label = "Live GitHub Diff"
        first_files = ", ".join(file_names[:2]) + ("..." if len(file_names) > 2 else "")
        file_part = f" ({first_files})" if first_files else ""
        summary = (
            f"Fetched {src_label}: {len(files)} file(s){file_part}, +{added} / -{removed} lines"
        )
    elif node_name == "index_and_retrieve_rag":
        chunks = node_data.get("rag_citations") or []
        citations = [str(c.get("citation_id", "")) for c in chunks if c.get("citation_id")][:8]
        details = {
            "query": str(node_data.get("rag_query") or ""),
            "chunks_count": len(chunks),
            "citations": citations,
        }
        summary = f"Retrieved {len(chunks)} doc chunk(s) via hybrid pgvector + BM25 RRF"
    elif node_name == "static_precheck":
        static_findings = node_data.get("static_findings") or []
        files_scanned = int(node_data.get("files_scanned") or 0)
        rules = [
            "hardcoded_secrets",
            "eval_exec",
            "shell_true",
            "bare_except",
            "sql_interpolation",
        ]
        preview = [
            f"{f.get('file_path', '')}:{f.get('line_number', 0)} [{f.get('rule_id', '')}]"
            for f in static_findings[:5]
            if isinstance(f, dict)
        ]
        details = {
            "files_scanned": files_scanned,
            "rules_checked": rules,
            "findings_count": len(static_findings),
            "findings_preview": preview,
        }
        summary = (
            f"Scanned {files_scanned} file(s) across {len(rules)} AST/regex rules: "
            f"{len(static_findings)} issue(s)"
        )
    elif node_name == "llm_code_and_docs_review":
        raw_tools = node_data.get("tool_call_trace") or []
        tool_calls = [
            {
                "tool_name": str(tc.get("tool_name", "")),
                "result_summary": str(tc.get("result_summary", ""))[:160],
                "latency_ms": float(tc.get("latency_ms", 0.0)),
            }
            for tc in raw_tools
            if isinstance(tc, dict)
        ]
        raw_count = len(node_data.get("raw_llm_findings") or []) + len(
            node_data.get("docs_drift_findings") or []
        )
        model_id = str(node_data.get("resolved_model_id") or "")
        telemetry = node_data.get("telemetry") or {}
        details = {
            "resolved_model_id": model_id,
            "latency_ms": float(telemetry.get("latency_ms", 0.0)),
            "estimated_cost_usd": float(telemetry.get("estimated_cost_usd", 0.0)),
            "raw_findings_count": raw_count,
            "tool_calls": tool_calls,
        }
        summary = (
            f"Model {model_id or 'router'} ran {len(tool_calls)} tool call(s), "
            f"drafted {raw_count} finding(s)"
        )
    elif node_name == "hallucination_and_eval_guard":
        verified = node_data.get("verified_findings") or []
        verified_count = len(verified)
        stripped_count = int(node_data.get("hallucination_flags") or 0)
        reasons = [str(r) for r in (node_data.get("hallucination_reasons") or [])]
        verified_preview = [
            f"{f.get('file_path', '')}:{f.get('line_number', 0)} ({f.get('severity', 'medium')})"
            for f in verified[:5]
            if isinstance(f, dict)
        ]
        details = {
            "verified_count": verified_count,
            "stripped_count": stripped_count,
            "stripped_reasons": reasons,
            "verified_preview": verified_preview,
        }
        summary = (
            f"Verified {verified_count} finding(s); stripped {stripped_count} hallucinated item(s)"
        )
    elif node_name == "generate_fix_patch":
        rev = int(node_data.get("revision_count") or 0)
        patch_text = str(node_data.get("proposed_patch") or "")
        patch_lines = len(patch_text.splitlines()) if patch_text else 0
        details = {
            "attempt": rev + 1,
            "patch_lines_count": patch_lines,
            "targeted_findings_count": len(node_data.get("verified_findings") or []),
        }
        summary = f"Synthesized {patch_lines}-line fix patch (attempt #{rev + 1})"
    elif node_name == "validate_fix_patch":
        passed = bool(node_data.get("patch_validation_passed", True))
        errors = [str(e) for e in (node_data.get("patch_validation_errors") or [])]
        retries = int(node_data.get("patch_retry_count") or 0)
        will_retry = not passed and retries < 2
        details = {
            "attempt": retries + (1 if passed else 0),
            "passed": passed,
            "will_retry": will_retry,
            "errors": errors,
        }
        summary = (
            "Patch passed Python AST syntax & security validation"
            if passed
            else f"Patch failed validation ({len(errors)} error(s)); Reflexion retry #{retries}"
        )
    elif node_name == "hitl_approval_gate":
        rev = int(node_data.get("revision_count") or 0)
        details = {
            "hitl_item_id": str(node_data.get("hitl_item_id") or ""),
            "thread_id": str(node_data.get("thread_id") or ""),
            "revision_count": rev,
        }
        summary = "Paused at HITL approval gate awaiting human review"

    return {
        "review_id": review_id,
        "node": node_name,
        "summary": summary,
        "details": details,
        "hallucination_flags": node_data.get("hallucination_flags"),
    }


async def _execute_review_task(
    review_id: str,
    thread_id: str,
    req: ReviewStartRequest,
    llm_router: LLMRouter,
    queue: asyncio.Queue[dict[str, Any] | None],
    trigger_source: str = "manual",
    local_payload: dict[str, Any] | None = None,
) -> None:
    logger = get_logger("app.api.reviews")
    settings = get_settings()
    tier = req.model_tier or settings.agent_default_review_tier

    initial_state: dict[str, Any] = {
        "review_id": review_id,
        "thread_id": thread_id,
        "repo_url": req.repo_url,
        "pr_number": req.pr_number,
        "model_tier": tier,
        "use_sample_fallback": req.use_sample_fallback,
        "trigger_source": trigger_source,
    }
    if local_payload is not None:
        initial_state["local_diff_text"] = local_payload.get("diff_text")
        initial_state["diff_source"] = "local_watcher"
        initial_state["pr_payload"] = {
            "repo": local_payload.get("repo", req.repo_url),
            "pr_number": req.pr_number,
            "title": local_payload.get("commit_summary")
            or f"Local diff on {local_payload.get('branch', 'HEAD')}",
            "author": "local-watcher",
            "base_branch": "HEAD",
            "head_branch": local_payload.get("branch", "HEAD"),
            "source": "local_watcher",
            "fallback_reason": None,
            "diff_text": local_payload.get("diff_text", ""),
        }

    try:
        await queue.put(
            {
                "event": "node_started",
                "data": {
                    "review_id": review_id,
                    "node": "fetch_pr_and_docs",
                    "active_message": _NODE_ACTIVE_MESSAGES["fetch_pr_and_docs"],
                },
            }
        )
        async with get_compiled_review_graph(llm_router=llm_router) as graph:
            async for chunk in graph.astream(
                initial_state,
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
                                "summary": "Paused at HITL approval gate awaiting human review",
                            },
                        }
                    )
                    continue

                for node_name, node_data in chunk.items():
                    data_dict = node_data if isinstance(node_data, dict) else {}
                    await queue.put(
                        {
                            "event": "node_update",
                            "data": _build_node_sse_payload(review_id, node_name, data_dict),
                        }
                    )
                    next_node = _next_node_after(node_name, data_dict)
                    if next_node and next_node in _NODE_ACTIVE_MESSAGES:
                        await queue.put(
                            {
                                "event": "node_started",
                                "data": {
                                    "review_id": review_id,
                                    "node": next_node,
                                    "active_message": _NODE_ACTIVE_MESSAGES[next_node],
                                },
                            }
                        )
    except Exception as exc:
        safe_error = (
            redact_secrets(exc.user_message)
            if isinstance(exc, GitHubFetchError)
            else format_exception_for_log(exc)
        )
        error_payload: dict[str, Any] = {
            "review_id": review_id,
            "error": safe_error,
            "error_code": (
                exc.code if isinstance(exc, GitHubFetchError) else "review_execution_failed"
            ),
        }
        if isinstance(exc, GitHubFetchError) and exc.retry_after_sec is not None:
            error_payload["retry_after_sec"] = exc.retry_after_sec
        logger.error(
            "review_stream_execution_failed",
            review_id=review_id,
            error=safe_error,
            error_code=error_payload["error_code"],
        )
        factory = get_session_factory()
        async with factory() as session, session.begin():
            review = await session.get(Review, uuid.UUID(review_id))
            if review is not None:
                review.status = "failed"
        await queue.put(
            {
                "event": "error",
                "data": error_payload,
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
        await _execute_review_task(review_id, thread_id, req, llm_router, queue, "manual", None)
        async with factory() as session:
            row = await session.get(Review, uuid.UUID(review_id))
            current_status = row.status if row else "paused_for_human"
    else:
        task = asyncio.create_task(
            _execute_review_task(review_id, thread_id, req, llm_router, queue, "manual", None)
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


@router.post(
    "/start-local", response_model=ReviewStartResponse, status_code=status.HTTP_202_ACCEPTED
)
async def start_local_review(
    req: LocalReviewStartRequest,
    llm_router: LLMRouter = Depends(get_llm_router),  # noqa: B008
) -> ReviewStartResponse:
    """Launch a LangGraph review directly from a local git diff."""
    settings = get_settings()
    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    tier = req.model_tier or settings.agent_default_review_tier
    repo_label = f"local://{req.repo_name}@{req.branch}"

    factory = get_session_factory()
    async with factory() as session, session.begin():
        session.add(
            Review(
                id=uuid.UUID(review_id),
                repo_url=repo_label,
                pr_number=0,
                status="queued",
                model_tier=tier,
            )
        )

    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    _STREAM_QUEUES[review_id] = queue

    wrapped_req = ReviewStartRequest(
        repo_url=repo_label,
        pr_number=0,
        model_tier=tier,
        use_sample_fallback=False,
        run_sync=req.run_sync,
    )
    local_payload = {
        "repo": req.repo_name,
        "branch": req.branch,
        "commit_summary": req.commit_summary,
        "diff_text": req.diff_text,
    }

    if req.run_sync:
        await _execute_review_task(
            review_id, thread_id, wrapped_req, llm_router, queue, "local_watcher", local_payload
        )
        async with factory() as session:
            row = await session.get(Review, uuid.UUID(review_id))
            current_status = row.status if row else "paused_for_human"
    else:
        task = asyncio.create_task(
            _execute_review_task(
                review_id,
                thread_id,
                wrapped_req,
                llm_router,
                queue,
                "local_watcher",
                local_payload,
            )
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
                yield _format_sse(msg["event"], msg["data"])
        finally:
            _STREAM_QUEUES.pop(review_id, None)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
