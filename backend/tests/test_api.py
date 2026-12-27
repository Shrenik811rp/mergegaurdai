"""Phase 6 tests for FastAPI endpoints, SSE streaming, HITL queue, Prompt Lab, and Analytics."""

import json
import uuid

import httpx
from sqlalchemy import delete

from app.api.deps import get_llm_router
from app.db.models import Review
from app.db.mongodb import (
    get_agent_traces_collection,
    get_audit_logs_collection,
    get_pr_diffs_collection,
    get_prompt_templates_collection,
)
from app.db.postgres import get_session_factory
from app.main import app
from app.services.llm_router import LLMCompletionRequest, LLMCompletionResponse


class _StubAPILLMRouter:
    """Deterministic stub LLMRouter for Phase 6 API and SSE tests."""

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        is_drift = "Documentation Drift Auditor" in request.messages[0].content
        if is_drift:
            payload: dict[str, object] = {"drift_findings": []}
        else:
            payload = {
                "findings": [
                    {
                        "file_path": "backend/app/auth.py",
                        "line_number": 12,
                        "severity": "high",
                        "category": "security",
                        "message": "Avoid eval() and hardcoded secret in verify_token.",
                        "suggested_fix": "Use os.environ and hmac.compare_digest.",
                        "doc_citation": "",
                    }
                ]
            }
        return LLMCompletionResponse(
            content=json.dumps(payload),
            provider="stub",
            model_id="stub/api-model",
            tier_requested=request.model,
            latency_ms=3.5,
            estimated_cost_usd=0.0001,
        )


async def test_openapi_docs_health_and_prometheus_metrics() -> None:
    """Verify OpenAPI paths, /docs, /health/ready, and Prometheus /metrics."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        openapi_resp = await client.get("/openapi.json")
        assert openapi_resp.status_code == 200
        paths = openapi_resp.json()["paths"]
        for prefix in (
            "/api/v1/models/",
            "/api/v1/rag/",
            "/api/v1/reviews/",
            "/api/v1/hitl/",
            "/api/v1/prompts",
            "/api/v1/analytics/",
        ):
            assert any(p.startswith(prefix) for p in paths), f"Missing {prefix} in OpenAPI"

        docs_resp = await client.get("/docs")
        assert docs_resp.status_code == 200

        ready_resp = await client.get("/health/ready")
        assert ready_resp.status_code == 200

        metrics_resp = await client.get("/metrics")
        assert metrics_resp.status_code == 200
        assert "http_request" in metrics_resp.text
        assert "mergeguard_redis_cache" in metrics_resp.text


async def test_reviews_start_sse_stream_and_hitl_approve_flow() -> None:
    """Verify /reviews/start -> SSE /stream -> /hitl/queue -> /decision -> 409 on replay."""
    app.dependency_overrides[get_llm_router] = lambda: _StubAPILLMRouter()
    repo_url = f"sample://mergeguard/api-{uuid.uuid4().hex[:6]}"
    review_id: str | None = None

    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            start_resp = await client.post(
                "/api/v1/reviews/start",
                json={"repo_url": repo_url, "pr_number": 55, "use_sample_fallback": True},
            )
            assert start_resp.status_code == 202
            start_data = start_resp.json()
            review_id = start_data["review_id"]
            assert start_data["stream_url"] == f"/api/v1/reviews/{review_id}/stream"

            events: list[str] = []
            async with client.stream("GET", start_data["stream_url"]) as sse_resp:
                assert sse_resp.status_code == 200
                assert "text/event-stream" in sse_resp.headers["content-type"]
                async for line in sse_resp.aiter_lines():
                    if line.startswith("event: "):
                        events.append(line.removeprefix("event: ").strip())

            assert "hitl_paused" in events
            assert "node_update" in events

            detail_resp = await client.get(f"/api/v1/reviews/{review_id}")
            assert detail_resp.status_code == 200
            assert detail_resp.json()["review"]["status"] == "paused_for_human"

            queue_resp = await client.get("/api/v1/hitl/queue", params={"status": "pending"})
            assert queue_resp.status_code == 200
            matching = [
                item
                for item in queue_resp.json()["items"]
                if item["review_id"] == review_id
            ]
            assert len(matching) == 1
            hitl_item_id = matching[0]["hitl_item_id"]

            hitl_detail = await client.get(f"/api/v1/hitl/{hitl_item_id}")
            assert hitl_detail.status_code == 200
            assert hitl_detail.json()["hitl_item"]["status"] == "pending"

            decide_resp = await client.post(
                f"/api/v1/hitl/{hitl_item_id}/decision",
                json={"decision": "approved", "reviewer_note": "Ship it"},
            )
            assert decide_resp.status_code == 200
            decide_data = decide_resp.json()
            assert decide_data["review_status"] == "completed"
            assert decide_data["approval_token"]

            replay_resp = await client.post(
                f"/api/v1/hitl/{hitl_item_id}/decision",
                json={"decision": "rejected", "reviewer_note": "Too late"},
            )
            assert replay_resp.status_code == 409
    finally:
        app.dependency_overrides.clear()
        if review_id:
            factory = get_session_factory()
            async with factory() as session, session.begin():
                await session.execute(delete(Review).where(Review.id == uuid.UUID(review_id)))
            await get_pr_diffs_collection().delete_many({"review_id": review_id})
            await get_agent_traces_collection().delete_many({"review_id": review_id})
        await get_audit_logs_collection().delete_many({"repo_url": repo_url})


async def test_hitl_audit_export_json_and_csv() -> None:
    """Verify /api/v1/hitl/audit-export returns JSON and downloadable CSV."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        json_resp = await client.get("/api/v1/hitl/audit-export", params={"format": "json"})
        assert json_resp.status_code == 200
        assert isinstance(json_resp.json()["records"], list)

        csv_resp = await client.get("/api/v1/hitl/audit-export", params={"format": "csv"})
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        assert "audit_id,action,repo_url" in csv_resp.text


async def test_prompts_lab_list_create_and_strict_render() -> None:
    """Verify Prompt Lab list, create, 422 on missing vars, and strict rendering."""
    custom_name = f"custom_lab_{uuid.uuid4().hex[:8]}"
    transport = httpx.ASGITransport(app=app)

    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            list_resp = await client.get("/api/v1/prompts")
            assert list_resp.status_code == 200
            names = {t["name"] for t in list_resp.json()["templates"]}
            assert {"code_review_v1", "docs_drift_v1", "rag_qa_v1"}.issubset(names)

            create_resp = await client.post(
                "/api/v1/prompts",
                json={
                    "name": custom_name,
                    "version": "1.0.0",
                    "description": "Custom test template",
                    "default_tier": "tier:lightweight",
                    "required_variables": ["topic"],
                    "system_prompt": "Be concise.",
                    "user_template": "Explain {{ topic }}.",
                },
            )
            assert create_resp.status_code == 201

            bad_render = await client.post(
                f"/api/v1/prompts/{custom_name}/render",
                json={"variables": {}},
            )
            assert bad_render.status_code == 422

            ok_render = await client.post(
                f"/api/v1/prompts/{custom_name}/render",
                json={"variables": {"topic": "pgvector"}},
            )
            assert ok_render.status_code == 200
            assert ok_render.json()["rendered_user"] == "Explain pgvector."
    finally:
        await get_prompt_templates_collection().delete_many({"name": custom_name})


async def test_analytics_bi_ai_infra_endpoints() -> None:
    """Verify 3-in-1 analytics endpoints return valid live database aggregations."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        bi_resp = await client.get("/api/v1/analytics/bi")
        assert bi_resp.status_code == 200
        bi = bi_resp.json()
        assert bi["total_reviews"] >= 0
        assert "hitl_approval_rate" in bi

        ai_resp = await client.get("/api/v1/analytics/ai")
        assert ai_resp.status_code == 200
        ai = ai_resp.json()
        assert "eval_summary" in ai
        assert isinstance(ai["per_model_breakdown"], list)

        infra_resp = await client.get("/api/v1/analytics/infra")
        assert infra_resp.status_code == 200
        infra = infra_resp.json()
        assert "cache" in infra
        assert "latency" in infra
        assert infra["dependencies"]["postgres"]["status"] == "healthy"
