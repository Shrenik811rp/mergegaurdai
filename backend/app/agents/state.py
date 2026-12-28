"""Typed LangGraph state definition for the MergeGuard AI PR-review workflow."""

from typing import Any, TypedDict


class ReviewState(TypedDict, total=False):
    """Shared state passed across all nodes of the PR-review StateGraph."""

    # Inputs
    review_id: str
    thread_id: str
    repo_url: str
    pr_number: int
    model_tier: str
    use_sample_fallback: bool
    trigger_source: str
    local_diff_text: str | None

    # Intermediate artifacts
    pr_payload: dict[str, Any]
    diff_source: str
    fallback_reason: str | None
    mongo_diff_id: str
    rag_citations: list[dict[str, Any]]
    static_findings: list[dict[str, Any]]
    raw_llm_findings: list[dict[str, Any]]
    docs_drift_findings: list[dict[str, Any]]
    verified_findings: list[dict[str, Any]]
    hallucination_flags: int
    hallucination_reasons: list[str]
    tool_call_trace: list[dict[str, Any]]
    proposed_patch: str
    patch_validation_passed: bool
    patch_retry_count: int
    patch_validation_errors: list[str]
    revision_count: int
    human_feedback: str
    revision_history: list[dict[str, Any]]
    resolved_model_id: str
    telemetry: dict[str, Any]
    node_trace: list[str]

    # HITL & Output
    hitl_item_id: str
    hitl_decision: str
    approval_token: str
    reviewer_note: str
    final_status: str
    action_result: dict[str, Any]
