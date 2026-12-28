"""Offline-safe unit tests for partial-diff AST scanning, guard dedupe, and HITL dismissal."""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from mcp_server.tools import run_static_code_checks, verify_diff_line_numbers  # noqa: E402


def test_partial_diff_static_check_suppresses_syntax_error() -> None:
    """Partial hunk fragments skip SYNTAX_ERROR while still catching regex security rules."""
    partial_fragment = (
        "        return HTMLResponse(content=html)\n"
        "    debug_key = 'sk-samplehardcodedsecret123456'\n"
    )
    partial_res = run_static_code_checks(
        "fastapi/openapi/docs.py", partial_fragment, is_partial_diff=True
    )
    rule_ids = [f["rule_id"] for f in partial_res["findings"]]
    assert "SYNTAX_ERROR" not in rule_ids
    assert "HARDCODED_SECRET" in rule_ids

    full_res = run_static_code_checks(
        "fastapi/openapi/docs.py", "def broken(:\n    pass", is_partial_diff=False
    )
    full_rule_ids = [f["rule_id"] for f in full_res["findings"]]
    assert "SYNTAX_ERROR" in full_rule_ids


@pytest.mark.asyncio
async def test_guard_strips_out_of_hunk_static_findings_and_deduplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Out-of-hunk static findings are stripped and duplicate findings are deduplicated."""
    from app.agents import review_graph as rg_mod
    from app.services.llm_router import LLMCompletionResponse

    diff_text = (
        "diff --git a/fastapi/openapi/docs.py b/fastapi/openapi/docs.py\n"
        "--- a/fastapi/openapi/docs.py\n"
        "+++ b/fastapi/openapi/docs.py\n"
        "@@ -20,2 +20,4 @@ def get_swagger_ui_html():\n"
        "+    debug_key = 'sk-samplehardcodedsecret123456'\n"
        "+    return True\n"
    )

    class _StubRouter:
        async def complete_with_tools(self, **kwargs: Any) -> LLMCompletionResponse:
            return LLMCompletionResponse(
                provider="offline",
                model_id="deterministic",
                content="{}",
                latency_ms=0.0,
                estimated_cost_usd=0.0,
            )

    class _StubPrompts:
        pass

    async def _fake_get_prompt(name: str) -> Any:
        from app.prompts.registry import PromptTemplateSpec

        return PromptTemplateSpec(
            name=name,
            version="1.0.0",
            description="stub",
            default_tier="tier:lightweight",
            required_variables=["repo", "pr_number", "diff_text", "rag_context", "static_findings"]
            if "code" in name
            else ["repo", "pr_number", "diff_text", "rag_context"],
            system_prompt="sys",
            user_template="{{ repo }}",
        )

    async def _fake_rag(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"chunks": []}

    class _FakeSession:
        async def __aenter__(self) -> _FakeSession:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        def begin(self) -> _FakeSession:
            return self

        async def get(self, model: Any, pk: Any) -> None:
            return None

    class _FakeColl:
        async def update_one(self, *args: Any, **kwargs: Any) -> None:
            return None

    monkeypatch.setattr(rg_mod, "get_prompt_template", _fake_get_prompt)
    monkeypatch.setattr(rg_mod, "rag_query_repo_docs", _fake_rag)
    monkeypatch.setattr(rg_mod, "get_session_factory", lambda: (lambda: _FakeSession()))
    monkeypatch.setattr(rg_mod, "get_agent_traces_collection", lambda *_a: _FakeColl())

    # Verify verify_diff_line_numbers rejects line 15 (outside @@ +20,4 @@)
    chk = verify_diff_line_numbers(diff_text, "fastapi/openapi/docs.py", 15)
    assert chk["valid"] is False

    graph = rg_mod._build_workflow(llm_router=_StubRouter())  # type: ignore[arg-type]
    guard_fn = graph.nodes["hallucination_and_eval_guard"].runnable.afunc

    state = {
        "review_id": str(uuid.uuid4()),
        "thread_id": "thr-test",
        "repo_url": "https://github.com/fastapi/fastapi/pull/1",
        "pr_number": 1,
        "pr_payload": {"diff_text": diff_text},
        "rag_citations": [],
        "static_findings": [
            {
                "file_path": "fastapi/openapi/docs.py",
                "line_number": 15,
                "severity": "high",
                "rule_id": "SYNTAX_ERROR",
                "message": "Out-of-hunk false positive",
            },
            {
                "file_path": "fastapi/openapi/docs.py",
                "line_number": 20,
                "severity": "high",
                "rule_id": "HARDCODED_SECRET",
                "message": "Secret on valid line 20",
            },
        ],
        "raw_llm_findings": [
            {
                "file_path": "fastapi/openapi/docs.py",
                "line_number": 20,
                "severity": "high",
                "category": "HARDCODED_SECRET",
                "rule_id": "HARDCODED_SECRET",
                "message": "Duplicate secret on valid line 20",
            }
        ],
        "docs_drift_findings": [],
        "tool_call_trace": [],
        "telemetry": {},
        "node_trace": [],
    }

    out = await asyncio.wait_for(guard_fn(state), timeout=10)
    verified = out["verified_findings"]
    assert len(verified) == 1
    assert verified[0]["line_number"] == 20
    assert out["hallucination_flags"] == 1
    assert any("15" in r for r in out["hallucination_reasons"])


def test_dismiss_hitl_item_rejects_approved_and_preserves_audit_logs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DELETE /api/v1/hitl/{id} returns 409 for approved items and logs ITEM_DISMISSED."""
    from app.api import hitl as hitl_mod
    from app.db.models import HitlQueueItem, Review
    from app.main import app

    approved_id = uuid.uuid4()
    pending_id = uuid.uuid4()
    pending_review_id = uuid.uuid4()

    store_hitl: dict[uuid.UUID, Any] = {
        approved_id: HitlQueueItem(
            id=approved_id,
            review_id=uuid.uuid4(),
            thread_id="thr-approved",
            status="approved",
        ),
        pending_id: HitlQueueItem(
            id=pending_id,
            review_id=pending_review_id,
            thread_id="thr-pending",
            status="pending",
        ),
    }
    store_review: dict[uuid.UUID, Any] = {
        pending_review_id: Review(
            id=pending_review_id,
            repo_url="sample://mergeguard/demo",
            pr_number=42,
            model_tier="tier:lightweight",
            status="paused_for_human",
        )
    }
    audit_events: list[dict[str, Any]] = []

    class _FakeSession:
        async def __aenter__(self) -> _FakeSession:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        def begin(self) -> _FakeSession:
            return self

        async def get(self, model: Any, pk: Any) -> Any:
            if model is HitlQueueItem:
                return store_hitl.get(pk)
            if model is Review:
                return store_review.get(pk)
            return None

        async def delete(self, obj: Any) -> None:
            if isinstance(obj, HitlQueueItem):
                store_hitl.pop(obj.id, None)
            elif isinstance(obj, Review):
                store_review.pop(obj.id, None)

    class _FakeColl:
        async def delete_many(self, *_a: Any, **_kw: Any) -> None:
            return None

        async def insert_one(self, doc: dict[str, Any]) -> None:
            audit_events.append(doc)

    fake_coll = _FakeColl()
    monkeypatch.setattr(hitl_mod, "get_session_factory", lambda: (lambda: _FakeSession()))
    monkeypatch.setattr(hitl_mod, "get_pr_diffs_collection", lambda: fake_coll)
    monkeypatch.setattr(hitl_mod, "get_agent_traces_collection", lambda: fake_coll)
    monkeypatch.setattr(hitl_mod, "get_audit_logs_collection", lambda: fake_coll)

    client = TestClient(app)

    res_409 = client.delete(f"/api/v1/hitl/{approved_id}")
    assert res_409.status_code == 409

    res_ok = client.delete(f"/api/v1/hitl/{pending_id}")
    assert res_ok.status_code == 200
    assert res_ok.json()["dismissed"] is True
    assert pending_id not in store_hitl
    assert pending_review_id not in store_review
    assert len(audit_events) == 1
    assert audit_events[0]["action"] == "ITEM_DISMISSED"
