"""GitHub webhook receiver and recent autonomous-trigger feed."""

import asyncio
import hashlib
import hmac
import json
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import get_llm_router
from app.api.reviews import (
    _STREAM_QUEUES,
    ReviewStartRequest,
    _execute_review_task,
)
from app.core.config import get_settings
from app.db.models import Review
from app.db.mongodb import get_agent_traces_collection
from app.db.postgres import get_session_factory
from app.services.llm_router import LLMRouter

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

_HANDLED_PR_ACTIONS = frozenset({"opened", "synchronize", "reopened"})


def verify_github_signature(secret: str, raw_body: bytes, signature_header: str | None) -> bool:
    """Verify GitHub X-Hub-Signature-256 HMAC-SHA256 header against raw request bytes."""
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


@router.post("/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    llm_router: LLMRouter = Depends(get_llm_router),  # noqa: B008
) -> dict[str, Any]:
    """Handle GitHub pull_request webhook events with optional HMAC-SHA256 verification."""
    settings = get_settings()
    raw_body = await request.body()

    if settings.github_webhook_secret:
        sig = request.headers.get("X-Hub-Signature-256")
        if not verify_github_signature(settings.github_webhook_secret, raw_body, sig):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-Hub-Signature-256 webhook signature",
            )

    event_type = request.headers.get("X-GitHub-Event", "").strip().lower()
    if event_type != "pull_request":
        return {"ignored": True, "reason": f"Unhandled event '{event_type or 'unknown'}'"}

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload") from exc

    action = str(payload.get("action", "")).strip().lower()
    if action not in _HANDLED_PR_ACTIONS:
        return {"ignored": True, "reason": f"Ignored pull_request action '{action}'"}

    pr_info = payload.get("pull_request") or {}
    repo_info = payload.get("repository") or {}
    repo_url = str(
        repo_info.get("html_url")
        or repo_info.get("full_name")
        or ""
    ).strip()
    pr_number = int(pr_info.get("number") or payload.get("number") or 0)
    if not repo_url or pr_number <= 0:
        raise HTTPException(status_code=400, detail="Missing repository or pull_request.number")

    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    tier = settings.agent_default_review_tier

    factory = get_session_factory()
    async with factory() as session, session.begin():
        session.add(
            Review(
                id=uuid.UUID(review_id),
                repo_url=repo_url,
                pr_number=pr_number,
                status="queued",
                model_tier=tier,
            )
        )

    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    _STREAM_QUEUES[review_id] = queue

    req = ReviewStartRequest(
        repo_url=repo_url,
        pr_number=pr_number,
        model_tier=tier,
        use_sample_fallback=False,
    )
    background_tasks.add_task(
        _execute_review_task,
        review_id,
        thread_id,
        req,
        llm_router,
        queue,
        "github_webhook",
        None,
    )

    return {
        "accepted": True,
        "review_id": review_id,
        "thread_id": thread_id,
        "repo_url": repo_url,
        "pr_number": pr_number,
        "trigger_source": "github_webhook",
        "stream_url": f"/api/v1/reviews/{review_id}/stream",
    }


@router.get("/recent")
async def list_recent_autonomous_runs() -> dict[str, Any]:
    """List recent reviews triggered by GitHub webhooks or the local watcher."""
    traces_coll = get_agent_traces_collection()
    auto_traces = await (
        traces_coll.find({"trigger_source": {"$in": ["github_webhook", "local_watcher"]}})
        .sort("updated_at", -1)
        .limit(25)
        .to_list(length=25)
    )
    trace_by_review: dict[str, dict[str, Any]] = {
        str(t.get("review_id")): t for t in auto_traces if t.get("review_id")
    }

    factory = get_session_factory()
    async with factory() as session:
        stmt = select(Review).order_by(Review.created_at.desc()).limit(50)
        rows = list((await session.execute(stmt)).scalars().all())

    runs: list[dict[str, Any]] = []
    for r in rows:
        rid = str(r.id)
        trace = trace_by_review.get(rid)
        is_local_uri = r.repo_url.startswith("local://")
        if trace is None and not is_local_uri:
            continue
        trigger_source = str(
            (trace or {}).get("trigger_source")
            or ("local_watcher" if is_local_uri else "github_webhook")
        )
        runs.append(
            {
                "review_id": rid,
                "repo_url": r.repo_url,
                "pr_number": r.pr_number,
                "status": r.status,
                "trigger_source": trigger_source,
                "total_findings": r.total_findings,
                "hallucination_flags": r.hallucination_flags,
                "created_at": r.created_at.isoformat(),
            }
        )

    return {"count": len(runs), "runs": runs}
