"""Phase 5 tests for prompt templates, LangGraph StateGraph, and durable HITL pause/resume."""

import json
import sys
import uuid
from pathlib import Path

import pytest
from jinja2 import UndefinedError
from langgraph.types import Command
from sqlalchemy import delete, select

from app.agents.lc_tools import (
    MERGEGUARD_LC_TOOLS,
    get_openai_tool_schemas,
    lc_run_static_security_scan,
    lc_verify_diff_line,
)
from app.agents.review_graph import get_compiled_review_graph
from app.core.config import Settings
from app.db.models import HitlQueueItem, Review
from app.db.mongodb import (
    get_agent_traces_collection,
    get_audit_logs_collection,
    get_pr_diffs_collection,
    get_prompt_templates_collection,
)
from app.db.postgres import get_session_factory
from app.prompts.registry import TEMPLATES_DIR, load_template_from_yaml, render_prompt
from app.services.llm_router import (
    LLMCompletionRequest,
    LLMCompletionResponse,
    LLMMessage,
    LLMRouter,
    ToolCall,
)
from app.services.model_registry import ModelRegistryService

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from mcp_server.server import get_prompt_resource  # noqa: E402
from scripts.seed_prompts import seed_prompt_templates  # noqa: E402


async def test_prompt_templates_validate_render_and_seed_idempotently() -> None:
    """Verify YAML validation, StrictUndefined rendering, idempotent MongoDB seed & MCP resource."""
    for name in ("code_review_v1", "docs_drift_v1", "rag_qa_v1"):
        spec = load_template_from_yaml(TEMPLATES_DIR / f"{name}.yaml")
        assert spec.name == name

    code_spec = load_template_from_yaml(TEMPLATES_DIR / "code_review_v1.yaml")
    with pytest.raises(UndefinedError):
        render_prompt(code_spec, {"repo": "mergeguard/demo"})

    await get_prompt_templates_collection().delete_many(
        {"name": {"$in": ["code_review_v1", "docs_drift_v1", "rag_qa_v1"]}}
    )
    res1 = await seed_prompt_templates()
    assert res1["summary"]["inserted"] == 3
    assert res1["summary"]["unchanged"] == 0

    res2 = await seed_prompt_templates()
    assert res2["summary"]["inserted"] == 0
    assert res2["summary"]["unchanged"] == 3

    resource_payload = json.loads(await get_prompt_resource("code_review_v1"))
    assert resource_payload["status"] == "ok"
    assert resource_payload["template"]["name"] == "code_review_v1"


class _StubGraphLLMRouter:
    """Deterministic stub LLMRouter returning scripted code-review and docs-drift JSON."""

    def __init__(self, code_json: dict[str, object], drift_json: dict[str, object]) -> None:
        self._code_json = code_json
        self._drift_json = drift_json

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        is_drift = "Documentation Drift Auditor" in request.messages[0].content
        payload = self._drift_json if is_drift else self._code_json
        return LLMCompletionResponse(
            content=json.dumps(payload),
            provider="stub",
            model_id="stub/graph-model",
            tier_requested=request.model,
            latency_ms=4.2,
            estimated_cost_usd=0.0001,
        )

    async def complete_with_tools(
        self,
        tier: str,
        messages: list[LLMMessage],
        tools: list[dict[str, object]] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        request_id: str | None = None,
    ) -> LLMCompletionResponse:
        if "Generate a clean, syntactically valid Python code-fix patch" in messages[0].content:
            return LLMCompletionResponse(
                content="import os\nAPP_SECRET = os.environ.get('APP_SECRET', '')\n",
                provider="stub",
                model_id="stub/graph-model",
                tier_requested=tier,
                latency_ms=2.1,
                estimated_cost_usd=0.0001,
            )
        return await self.complete(
            LLMCompletionRequest(
                model=tier,
                messages=messages,
                tools=tools,
                max_tokens=max_tokens,
                temperature=temperature,
                request_id=request_id,
            )
        )


async def _cleanup_review_artifacts(review_id: str, repo_url: str) -> None:
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await session.execute(delete(Review).where(Review.id == uuid.UUID(review_id)))
    await get_pr_diffs_collection().delete_many({"review_id": review_id})
    await get_agent_traces_collection().delete_many({"review_id": review_id})
    await get_audit_logs_collection().delete_many({"repo_url": repo_url})


async def test_review_graph_pauses_at_hitl_and_catches_hallucinations() -> None:
    """Verify graph pauses at hitl_approval_gate and strips hallucinated diff lines."""
    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    repo_url = f"sample://mergeguard/graph-{uuid.uuid4().hex[:6]}"

    stub_router = _StubGraphLLMRouter(
        code_json={
            "findings": [
                {
                    "file_path": "backend/app/auth.py",
                    "line_number": 12,
                    "severity": "high",
                    "category": "security",
                    "message": "Hardcoded secret and eval() detected in verify_token.",
                    "suggested_fix": "Use os.environ and remove eval().",
                    "doc_citation": "",
                },
                {
                    "file_path": "backend/app/auth.py",
                    "line_number": 9999,
                    "severity": "low",
                    "category": "bug",
                    "message": "Hallucinated line number outside diff.",
                    "suggested_fix": "N/A",
                    "doc_citation": "",
                },
            ]
        },
        drift_json={"drift_findings": []},
    )

    try:
        async with get_compiled_review_graph(llm_router=stub_router) as graph:  # type: ignore[arg-type]
            result = await graph.ainvoke(
                {
                    "review_id": review_id,
                    "thread_id": thread_id,
                    "repo_url": repo_url,
                    "pr_number": 42,
                    "model_tier": "tier:balanced",
                    "use_sample_fallback": True,
                },
                config={"configurable": {"thread_id": thread_id}},
            )

        assert "__interrupt__" in result
        assert result["hallucination_flags"] >= 1
        verified_lines = {
            (f.get("file_path"), f.get("line_number")) for f in result["verified_findings"]
        }
        assert ("backend/app/auth.py", 9999) not in verified_lines
        assert ("backend/app/auth.py", 12) in verified_lines

        factory = get_session_factory()
        async with factory() as session:
            hitl = (
                await session.execute(
                    select(HitlQueueItem).where(HitlQueueItem.thread_id == thread_id)
                )
            ).scalar_one()
            assert hitl.status == "pending"
    finally:
        await _cleanup_review_artifacts(review_id, repo_url)


async def test_review_graph_durable_resume_approve_across_fresh_instance() -> None:
    """Verify a fresh compiled graph instance resumes a paused thread and posts review."""
    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    repo_url = f"sample://mergeguard/approve-{uuid.uuid4().hex[:6]}"

    stub_router = _StubGraphLLMRouter(
        code_json={
            "findings": [
                {
                    "file_path": "backend/app/auth.py",
                    "line_number": 12,
                    "severity": "high",
                    "category": "security",
                    "message": "Remove eval() from token check.",
                    "suggested_fix": "Use hmac.compare_digest.",
                    "doc_citation": "",
                }
            ]
        },
        drift_json={"drift_findings": []},
    )

    try:
        # Run 1: Pause at HITL gate
        async with get_compiled_review_graph(llm_router=stub_router) as graph1:  # type: ignore[arg-type]
            paused = await graph1.ainvoke(
                {
                    "review_id": review_id,
                    "thread_id": thread_id,
                    "repo_url": repo_url,
                    "pr_number": 88,
                    "model_tier": "tier:balanced",
                    "use_sample_fallback": True,
                },
                config={"configurable": {"thread_id": thread_id}},
            )
            assert "__interrupt__" in paused

        # Run 2: Brand-new graph instance simulates server restart and resumes via PostgresSaver
        async with get_compiled_review_graph(llm_router=stub_router) as graph2:  # type: ignore[arg-type]
            resumed = await graph2.ainvoke(
                Command(resume={"decision": "approved", "reviewer_note": "LGTM"}),
                config={"configurable": {"thread_id": thread_id}},
            )

        assert resumed["final_status"] == "completed"
        assert resumed["action_result"]["status"] == "dry_run_posted"

        factory = get_session_factory()
        async with factory() as session:
            review = await session.get(Review, uuid.UUID(review_id))
            assert review is not None
            assert review.status == "completed"

            hitl = (
                await session.execute(
                    select(HitlQueueItem).where(HitlQueueItem.thread_id == thread_id)
                )
            ).scalar_one()
            assert hitl.status == "approved"
            assert hitl.approval_token is not None

        trace_doc = await get_agent_traces_collection().find_one({"review_id": review_id})
        assert trace_doc is not None
        assert trace_doc["final_status"] == "completed"

        audit_doc = await get_audit_logs_collection().find_one(
            {"repo_url": repo_url, "action": "APPROVED_POST_EXECUTED"}
        )
        assert audit_doc is not None
    finally:
        await _cleanup_review_artifacts(review_id, repo_url)


async def test_review_graph_durable_resume_reject_skips_github_post() -> None:
    """Verify resuming with decision='rejected' skips GitHub posting and marks rejected."""
    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    repo_url = f"sample://mergeguard/reject-{uuid.uuid4().hex[:6]}"

    stub_router = _StubGraphLLMRouter(
        code_json={"findings": []},
        drift_json={"drift_findings": []},
    )

    try:
        async with get_compiled_review_graph(llm_router=stub_router) as graph1:  # type: ignore[arg-type]
            paused = await graph1.ainvoke(
                {
                    "review_id": review_id,
                    "thread_id": thread_id,
                    "repo_url": repo_url,
                    "pr_number": 99,
                    "model_tier": "tier:balanced",
                    "use_sample_fallback": True,
                },
                config={"configurable": {"thread_id": thread_id}},
            )
            assert "__interrupt__" in paused

        async with get_compiled_review_graph(llm_router=stub_router) as graph2:  # type: ignore[arg-type]
            resumed = await graph2.ainvoke(
                Command(resume={"decision": "rejected", "reviewer_note": "False positive"}),
                config={"configurable": {"thread_id": thread_id}},
            )

        assert resumed["final_status"] == "rejected"
        assert resumed["action_result"]["status"] == "skipped_rejected"

        factory = get_session_factory()
        async with factory() as session:
            review = await session.get(Review, uuid.UUID(review_id))
            assert review is not None
            assert review.status == "rejected"

            hitl = (
                await session.execute(
                    select(HitlQueueItem).where(HitlQueueItem.thread_id == thread_id)
                )
            ).scalar_one()
            assert hitl.status == "rejected"

        audit_doc = await get_audit_logs_collection().find_one(
            {"repo_url": repo_url, "action": "APPROVED_POST_EXECUTED"}
        )
        assert audit_doc is None
    finally:
        await _cleanup_review_artifacts(review_id, repo_url)


async def test_langchain_tools_and_openai_schemas() -> None:
    """Verify LangChain @tool wrappers and convert_to_openai_tool() schemas work."""
    schemas = get_openai_tool_schemas()
    assert len(schemas) == len(MERGEGUARD_LC_TOOLS) == 4
    tool_names = {s["function"]["name"] for s in schemas}
    assert tool_names == {
        "lc_fetch_github_pr",
        "lc_query_technical_docs",
        "lc_run_static_security_scan",
        "lc_verify_diff_line",
    }

    scan_res = lc_run_static_security_scan.invoke(
        {"file_path": "demo.py", "code": "import os\nVAL = os.environ.get('VAL')\n"}
    )
    assert scan_res["passed"] is True

    diff_res = lc_verify_diff_line.invoke(
        {
            "diff_text": "--- a/x.py\n+++ b/x.py\n@@ -1,1 +1,2 @@\n a = 1\n+b = 2\n",
            "cited_file": "x.py",
            "cited_line": 2,
        }
    )
    assert diff_res["valid"] is True


class _ToolAndReflexionStubRouter:
    """Stub router that triggers one tool call and one Reflexion patch retry."""

    def __init__(self) -> None:
        self.patch_attempts = 0

    async def complete_with_tools(
        self,
        tier: str,
        messages: list[LLMMessage],
        tools: list[dict[str, object]] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        request_id: str | None = None,
    ) -> LLMCompletionResponse:
        sys_text = messages[0].content
        if "Generate a clean, syntactically valid Python code-fix patch" in sys_text:
            self.patch_attempts += 1
            if self.patch_attempts == 1:
                return LLMCompletionResponse(
                    content="def broken_syntax(:\n    pass\n",
                    provider="stub",
                    model_id="stub/reflexion",
                    tier_requested=tier,
                    latency_ms=1.0,
                )
            return LLMCompletionResponse(
                content="import os\nTOKEN = os.environ.get('APP_TOKEN', '')\n",
                provider="stub",
                model_id="stub/reflexion",
                tier_requested=tier,
                latency_ms=1.0,
            )

        if "Documentation Drift Auditor" in sys_text:
            return LLMCompletionResponse(
                content=json.dumps({"drift_findings": []}),
                provider="stub",
                model_id="stub/reflexion",
                tier_requested=tier,
                latency_ms=1.0,
            )

        has_tool_result = any(m.role == "tool" for m in messages)
        if tools and not has_tool_result:
            return LLMCompletionResponse(
                content="",
                provider="stub",
                model_id="stub/reflexion",
                tier_requested=tier,
                latency_ms=1.0,
                tool_calls=[
                    ToolCall(
                        id="tc_demo_1",
                        name="lc_run_static_security_scan",
                        arguments={"file_path": "backend/app/auth.py", "code": "x = 1"},
                    )
                ],
            )
        return LLMCompletionResponse(
            content=json.dumps(
                {
                    "findings": [
                        {
                            "file_path": "backend/app/auth.py",
                            "line_number": 12,
                            "severity": "high",
                            "category": "security",
                            "message": "Tool-verified finding.",
                            "suggested_fix": "import os\nTOKEN = os.environ.get('TOKEN', '')",
                            "doc_citation": "",
                        }
                    ]
                }
            ),
            provider="stub",
            model_id="stub/reflexion",
            tier_requested=tier,
            latency_ms=1.0,
        )


async def test_review_graph_tool_calling_and_reflexion_retry() -> None:
    """Verify tool_call_trace recording and self-correcting Reflexion patch retry loop."""
    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    repo_url = f"sample://mergeguard/reflexion-{uuid.uuid4().hex[:6]}"
    stub_router = _ToolAndReflexionStubRouter()

    try:
        async with get_compiled_review_graph(llm_router=stub_router) as graph:  # type: ignore[arg-type]
            result = await graph.ainvoke(
                {
                    "review_id": review_id,
                    "thread_id": thread_id,
                    "repo_url": repo_url,
                    "pr_number": 55,
                    "model_tier": "tier:balanced",
                    "use_sample_fallback": True,
                },
                config={"configurable": {"thread_id": thread_id}},
            )

        assert "__interrupt__" in result
        assert len(result["tool_call_trace"]) == 1
        assert result["tool_call_trace"][0]["tool_name"] == "lc_run_static_security_scan"
        assert stub_router.patch_attempts == 2
        assert result["patch_retry_count"] == 1
        assert result["patch_validation_passed"] is True
    finally:
        await _cleanup_review_artifacts(review_id, repo_url)


async def test_review_graph_offline_fallback_completes_to_hitl() -> None:
    """Verify offline-fallback mode (zero API keys) completes cleanly to hitl_approval_gate."""
    review_id = str(uuid.uuid4())
    thread_id = f"thr-{uuid.uuid4().hex[:12]}"
    repo_url = f"sample://mergeguard/offline-{uuid.uuid4().hex[:6]}"

    offline_settings = Settings(
        gemini_api_key=None,
        openai_api_key=None,
        anthropic_api_key=None,
        openrouter_api_key=None,
    )
    offline_router = LLMRouter(
        registry=ModelRegistryService(settings=offline_settings),
        settings=offline_settings,
    )

    try:
        async with get_compiled_review_graph(llm_router=offline_router) as graph:
            result = await graph.ainvoke(
                {
                    "review_id": review_id,
                    "thread_id": thread_id,
                    "repo_url": repo_url,
                    "pr_number": 42,
                    "model_tier": "tier:lightweight",
                    "use_sample_fallback": True,
                },
                config={"configurable": {"thread_id": thread_id}},
            )

        assert "__interrupt__" in result
        assert result["resolved_model_id"] == "offline/deterministic-agent"
        assert len(result["verified_findings"]) >= 1
        assert len(result["tool_call_trace"]) >= 1
        assert result["patch_validation_passed"] is True
    finally:
        await _cleanup_review_artifacts(review_id, repo_url)
