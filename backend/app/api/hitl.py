"""Human-in-the-Loop (HITL) approval queue, resume decision, and audit export API."""

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from langgraph.types import Command
from pydantic import BaseModel
from sqlalchemy import select

from app.agents.review_graph import get_compiled_review_graph
from app.api.deps import get_llm_router
from app.db.models import HitlQueueItem, Review
from app.db.mongodb import (
    get_agent_traces_collection,
    get_audit_logs_collection,
    get_pr_diffs_collection,
)
from app.db.postgres import get_session_factory
from app.services.llm_router import LLMRouter

router = APIRouter(prefix="/api/v1/hitl", tags=["hitl"])


class HitlDecisionRequest(BaseModel):
    """Human decision payload to approve, reject, or request AI revision."""

    decision: Literal["approved", "rejected", "revise"]
    reviewer_note: str = ""


@router.get("/queue")
async def list_hitl_queue(
    item_status: Literal["pending", "approved", "rejected"] | None = Query(
        default=None, alias="status"
    ),
) -> dict[str, Any]:
    """List HITL queue items joined with Review metadata."""
    factory = get_session_factory()
    async with factory() as session:
        stmt = (
            select(HitlQueueItem, Review)
            .join(Review, HitlQueueItem.review_id == Review.id)
            .order_by(HitlQueueItem.created_at.desc())
        )
        if item_status:
            stmt = stmt.where(HitlQueueItem.status == item_status)
        rows = (await session.execute(stmt)).all()

    items = [
        {
            "hitl_item_id": str(hitl.id),
            "review_id": str(hitl.review_id),
            "thread_id": hitl.thread_id,
            "status": hitl.status,
            "approval_token": hitl.approval_token,
            "reviewer_note": hitl.reviewer_note,
            "decided_at": hitl.decided_at.isoformat() if hitl.decided_at else None,
            "created_at": hitl.created_at.isoformat(),
            "repo_url": review.repo_url,
            "pr_number": review.pr_number,
            "model_tier": review.model_tier,
            "resolved_model_id": review.resolved_model_id,
            "total_findings": review.total_findings,
            "hallucination_flags": review.hallucination_flags,
        }
        for hitl, review in rows
    ]
    return {"count": len(items), "items": items}


@router.get("/audit-export")
async def export_audit_logs(
    export_format: Literal["json", "csv"] = Query(default="json", alias="format"),
) -> Any:
    """Export immutable HITL audit logs from MongoDB as JSON or downloadable CSV."""
    coll = get_audit_logs_collection()
    docs = await coll.find({}).sort("created_at", -1).to_list(length=500)

    records: list[dict[str, Any]] = []
    for doc in docs:
        records.append(
            {
                "audit_id": str(doc.get("_id", "")),
                "action": str(doc.get("action", "")),
                "repo_url": str(doc.get("repo_url", "")),
                "pr_number": doc.get("pr_number", ""),
                "approval_token_prefix": str(doc.get("approval_token_prefix", "")),
                "details": doc.get("details", {}),
                "created_at": (
                    doc["created_at"].isoformat()
                    if hasattr(doc.get("created_at"), "isoformat")
                    else str(doc.get("created_at", ""))
                ),
            }
        )

    if export_format == "csv":
        buf = io.StringIO()
        fieldnames = [
            "audit_id",
            "action",
            "repo_url",
            "pr_number",
            "approval_token_prefix",
            "created_at",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for rec in records:
            writer.writerow({k: rec[k] for k in fieldnames})
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="mergeguard_audit_logs.csv"'
            },
        )

    return {"count": len(records), "records": records}


@router.get("/{item_id}")
async def get_hitl_item_detail(item_id: str) -> dict[str, Any]:
    """Return full HITL item context including diff, findings, and hallucination flags."""
    try:
        item_uuid = uuid.UUID(item_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="HITL item not found") from exc

    factory = get_session_factory()
    async with factory() as session:
        hitl = await session.get(HitlQueueItem, item_uuid)
        if hitl is None:
            raise HTTPException(status_code=404, detail="HITL item not found")
        review = await session.get(Review, hitl.review_id)

    review_id_str = str(hitl.review_id)
    diff_doc = await get_pr_diffs_collection().find_one({"review_id": review_id_str})
    trace_doc = await get_agent_traces_collection().find_one({"review_id": review_id_str})
    if diff_doc:
        diff_doc["_id"] = str(diff_doc["_id"])
    if trace_doc:
        trace_doc["_id"] = str(trace_doc["_id"])

    trace = trace_doc or {}
    tool_call_trace = list(trace.get("tool_call_trace") or [])
    node_trace = list(trace.get("node_trace") or [])
    if not tool_call_trace and not node_trace:
        try:
            async with get_compiled_review_graph() as graph:
                snap = await graph.aget_state({"configurable": {"thread_id": hitl.thread_id}})
                vals = (
                    snap.values
                    if hasattr(snap, "values") and isinstance(snap.values, dict)
                    else {}
                )
                tool_call_trace = list(vals.get("tool_call_trace") or [])
                node_trace = list(vals.get("node_trace") or [])
        except Exception:
            pass

    return {
        "hitl_item": {
            "hitl_item_id": str(hitl.id),
            "review_id": review_id_str,
            "thread_id": hitl.thread_id,
            "status": hitl.status,
            "approval_token": hitl.approval_token,
            "reviewer_note": hitl.reviewer_note,
            "decided_at": hitl.decided_at.isoformat() if hitl.decided_at else None,
        },
        "review": {
            "repo_url": review.repo_url if review else "",
            "pr_number": review.pr_number if review else 0,
            "status": review.status if review else "",
            "total_findings": review.total_findings if review else 0,
            "hallucination_flags": review.hallucination_flags if review else 0,
        },
        "verified_findings": trace.get("verified_findings", []),
        "hallucination_flags": trace.get(
            "hallucination_flags", review.hallucination_flags if review else 0
        ),
        "hallucination_reasons": trace.get("hallucination_reasons", []),
        "proposed_patch": trace.get("proposed_patch", ""),
        "patch_validation_passed": trace.get("patch_validation_passed", True),
        "tool_call_trace": tool_call_trace,
        "node_trace": node_trace,
        "trace_count": len(tool_call_trace) + len(node_trace),
        "revision_count": trace.get("revision_count", 0),
        "revision_history": trace.get("revision_history", []),
        "diff_source": trace.get("diff_source", "github_api"),
        "fallback_reason": trace.get("fallback_reason"),
        "trigger_source": trace.get("trigger_source", "manual"),
        "pr_diff": diff_doc,
        "agent_trace": trace_doc,
    }


@router.delete("/{item_id}")
async def dismiss_hitl_item(item_id: str) -> dict[str, Any]:
    """Dismiss a pending or rejected HITL item while preserving immutable audit_logs."""
    try:
        item_uuid = uuid.UUID(item_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="HITL item not found") from exc

    factory = get_session_factory()
    async with factory() as session, session.begin():
        hitl = await session.get(HitlQueueItem, item_uuid)
        if hitl is None:
            raise HTTPException(status_code=404, detail="HITL item not found")
        if hitl.status == "approved":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Approved HITL items cannot be dismissed",
            )
        review_uuid = hitl.review_id
        review_id_str = str(review_uuid)
        thread_id = hitl.thread_id
        prev_status = hitl.status
        review = await session.get(Review, review_uuid)
        repo_url = review.repo_url if review else ""
        pr_number = review.pr_number if review else 0

        await session.delete(hitl)
        if review is not None:
            await session.delete(review)

    await get_pr_diffs_collection().delete_many({"review_id": review_id_str})
    await get_agent_traces_collection().delete_many({"review_id": review_id_str})
    await get_audit_logs_collection().insert_one(
        {
            "action": "ITEM_DISMISSED",
            "hitl_item_id": item_id,
            "review_id": review_id_str,
            "thread_id": thread_id,
            "repo_url": repo_url,
            "pr_number": pr_number,
            "previous_status": prev_status,
            "created_at": datetime.now(UTC),
        }
    )
    return {"dismissed": True, "hitl_item_id": item_id, "review_id": review_id_str}


@router.post("/{item_id}/decision")
async def decide_hitl_item(
    item_id: str,
    req: HitlDecisionRequest,
    llm_router: LLMRouter = Depends(get_llm_router),  # noqa: B008
) -> dict[str, Any]:
    """Approve, reject, or request AI revision for a pending HITL item."""
    if req.decision == "revise" and not req.reviewer_note.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="reviewer_note is required when requesting AI revision ('revise')",
        )

    try:
        item_uuid = uuid.UUID(item_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="HITL item not found") from exc

    factory = get_session_factory()
    async with factory() as session:
        hitl = await session.get(HitlQueueItem, item_uuid)
        if hitl is None:
            raise HTTPException(status_code=404, detail="HITL item not found")
        if hitl.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"HITL item already decided with status '{hitl.status}'",
            )
        thread_id = hitl.thread_id
        review_id_str = str(hitl.review_id)

    async with get_compiled_review_graph(llm_router=llm_router) as graph:
        resumed = await graph.ainvoke(
            Command(resume={"decision": req.decision, "reviewer_note": req.reviewer_note}),
            config={"configurable": {"thread_id": thread_id}},
        )

    if req.decision == "revise":
        detail = await get_hitl_item_detail(item_id)
        return {
            **detail,
            "decision": "revise",
            "review_status": "paused_for_human",
        }

    return {
        "hitl_item_id": item_id,
        "review_id": review_id_str,
        "thread_id": thread_id,
        "decision": req.decision,
        "approval_token": resumed.get("approval_token", ""),
        "review_status": resumed.get("final_status", ""),
        "action_result": resumed.get("action_result", {}),
    }
