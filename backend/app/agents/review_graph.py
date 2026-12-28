"""LangGraph PR-review StateGraph with durable AsyncPostgresSaver HITL interrupt()."""

import ast
import json
import re
import secrets
import sys
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.prompts import ChatPromptTemplate
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from sqlalchemy import select

from app.agents.lc_tools import (
    MERGEGUARD_LC_TOOL_MAP,
    get_openai_tool_schemas,
    lc_run_static_security_scan,
)
from app.agents.state import ReviewState
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import HitlQueueItem, Review
from app.db.mongodb import get_agent_traces_collection, get_pr_diffs_collection
from app.db.postgres import get_session_factory
from app.prompts.registry import get_prompt_template, render_prompt
from app.services.llm_router import (
    LLMCompletionRequest,
    LLMCompletionResponse,
    LLMMessage,
    LLMRouter,
)

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from mcp_server.tools import (  # noqa: E402
    github_fetch_pr,
    github_post_approved_review,
    rag_query_repo_docs,
    run_static_code_checks,
    verify_diff_line_numbers,
)


def _parse_json_findings(raw_text: str, key: str) -> list[dict[str, Any]]:
    """Safely parse LLM JSON output, tolerating markdown code fences or malformed text."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return []

    if isinstance(parsed, dict):
        items = parsed.get(key, [])
        return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    return []


def _normalize_finding(finding: dict[str, Any]) -> dict[str, Any]:
    """Normalize finding aliases and defaults so UI/API consumers never hit missing keys."""
    file_val = str(finding.get("file_path") or finding.get("file") or "unknown")
    raw_line = finding.get("line_number")
    if raw_line is None:
        raw_line = finding.get("line")
    try:
        line_val = int(raw_line) if raw_line is not None else 0
    except (TypeError, ValueError):
        line_val = 0
    severity_val = str(finding.get("severity") or "medium").strip().lower() or "medium"
    category_val = str(finding.get("category") or finding.get("rule_id") or "code_review")
    rule_id_val = str(finding.get("rule_id") or category_val)
    message_val = str(finding.get("message") or finding.get("description") or "")
    fix_val = str(finding.get("suggested_fix") or finding.get("fix") or "")
    citation_val = str(finding.get("doc_citation") or "")
    return {
        **finding,
        "file": file_val,
        "file_path": file_val,
        "line": line_val,
        "line_number": line_val,
        "severity": severity_val,
        "category": category_val,
        "rule_id": rule_id_val,
        "message": message_val,
        "suggested_fix": fix_val,
        "doc_citation": citation_val,
    }


def _normalize_tool_trace_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Ensure tool_call_trace entries always carry string tool_name and float latency_ms."""
    raw_latency = entry.get("latency_ms", 0.0)
    try:
        latency_val = float(raw_latency)
    except (TypeError, ValueError):
        latency_val = 0.0
    return {
        **entry,
        "tool_name": str(entry.get("tool_name") or "unknown_tool"),
        "latency_ms": latency_val,
    }


def _extract_changed_files_code(diff_text: str) -> dict[str, str]:
    """Extract added lines grouped by file path from a unified diff for static checks."""
    files: dict[str, list[str]] = {}
    current_file: str | None = None

    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            path_part = line[4:].strip().removeprefix("b/")
            current_file = None if path_part == "/dev/null" else path_part
            continue
        if line.startswith(("--- ", "diff --git ", "@@ ")):
            continue
        if current_file and line.startswith("+") and not line.startswith("+++"):
            files.setdefault(current_file, []).append(line[1:])

    return {path: "\n".join(code_lines) for path, code_lines in files.items()}


_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _extract_valid_diff_lines(diff_text: str) -> list[tuple[str, int, str]]:
    """Return (file_path, new_line_number, line_text) for added lines in a unified diff."""
    entries: list[tuple[str, int, str]] = []
    current_file: str | None = None
    current_line = 0
    in_hunk = False

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ "):
            path_part = raw_line[4:].strip().removeprefix("b/")
            current_file = None if path_part == "/dev/null" else path_part
            in_hunk = False
            continue
        if raw_line.startswith("--- ") or raw_line.startswith("diff --git "):
            in_hunk = False
            continue
        if match := _HUNK_HEADER_RE.match(raw_line):
            current_line = int(match.group(1))
            in_hunk = True
            continue
        if not in_hunk or current_file is None:
            continue
        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            entries.append((current_file, current_line, raw_line[1:]))
            current_line += 1
        elif raw_line.startswith("-") and not raw_line.startswith("---"):
            continue
        else:
            current_line += 1

    return entries


def _suggest_fix_for_line(line_text: str, category: str) -> str:
    """Build a deterministic code-patch suggestion grounded in the diff line."""
    stripped = line_text.strip()
    lowered = stripped.lower()
    if "secret" in lowered or "key" in lowered or "password" in lowered or "token" in lowered:
        return (
            "import os\n"
            "# Load sensitive values from environment/secret manager instead of literals\n"
            "secret_value = os.environ[\"APP_SECRET_VALUE\"]"
        )
    if "shell=true" in lowered or "eval(" in lowered or "exec(" in lowered:
        return (
            "import subprocess\n"
            "# Pass an argument list with shell=False to prevent command injection\n"
            "subprocess.run([\"cmd\", \"arg\"], check=True, shell=False)"
        )
    if category == "docs_drift":
        return (
            "# Update API_SPEC.md / README.md to document the updated endpoint contract,\n"
            "# status codes, and required auth headers introduced in this PR."
        )
    return (
        "# Add explicit error handling, input validation, and structured logging\n"
        f"# Review line: {stripped[:120]}"
    )


def _synthesize_offline_findings(
    diff_text: str,
    static_findings: list[dict[str, Any]],
    rag_chunks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Synthesize deterministic code & docs-drift findings when no LLM key is active."""
    valid_lines = _extract_valid_diff_lines(diff_text)
    file_first_line: dict[str, tuple[int, str]] = {}
    for file_path, line_no, text in valid_lines:
        file_first_line.setdefault(file_path, (line_no, text))

    code_findings: list[dict[str, Any]] = []
    for sf in static_findings:
        file_path = str(sf.get("file_path", ""))
        fallback_line, fallback_text = file_first_line.get(file_path, (1, ""))
        raw_line = sf.get("line_number")
        line_no = int(raw_line) if isinstance(raw_line, int) and raw_line > 0 else fallback_line
        check = verify_diff_line_numbers(
            diff_text=diff_text, cited_file=file_path, cited_line=line_no
        )
        if not check["valid"] and file_path in file_first_line:
            line_no, fallback_text = file_first_line[file_path]
        rule_id = str(sf.get("rule_id", "STATIC_RULE"))
        code_findings.append(
            {
                "file_path": file_path,
                "line_number": line_no,
                "severity": str(sf.get("severity", "high")),
                "category": "security" if "SECRET" in rule_id or "SINK" in rule_id else "bug",
                "message": f"[Offline Deterministic Review] {sf.get('message', rule_id)}",
                "suggested_fix": _suggest_fix_for_line(fallback_text, "security"),
                "doc_citation": str(rag_chunks[0].get("citation_id", "")) if rag_chunks else "",
            }
        )

    if not code_findings and valid_lines:
        first_file, first_line, first_text = valid_lines[0]
        code_findings.append(
            {
                "file_path": first_file,
                "line_number": first_line,
                "severity": "medium",
                "category": "bug",
                "message": (
                    "[Offline Deterministic Review] Verify error handling, input validation, "
                    "and auth checks for modified code path."
                ),
                "suggested_fix": _suggest_fix_for_line(first_text, "bug"),
                "doc_citation": str(rag_chunks[0].get("citation_id", "")) if rag_chunks else "",
            }
        )

    drift_findings: list[dict[str, Any]] = []
    if rag_chunks and valid_lines:
        target_file, target_line, target_text = valid_lines[-1]
        citation_id = str(rag_chunks[0].get("citation_id", ""))
        drift_findings.append(
            {
                "file_path": target_file,
                "line_number": target_line,
                "severity": "medium",
                "category": "docs_drift",
                "message": (
                    f"[Offline Deterministic Review] Modified behavior in '{target_file}' "
                    f"may require updating documentation referenced at {citation_id}."
                ),
                "suggested_fix": _suggest_fix_for_line(target_text, "docs_drift"),
                "doc_citation": citation_id,
            }
        )

    return code_findings, drift_findings


async def _call_router_with_tools(
    router: Any,
    tier: str,
    messages: list[LLMMessage],
    tools: list[dict[str, Any]] | None = None,
    max_tokens: int = 1024,
    temperature: float = 0.0,
    request_id: str | None = None,
) -> LLMCompletionResponse:
    """Invoke complete_with_tools() when available, falling back to complete() for legacy stubs."""
    if hasattr(router, "complete_with_tools"):
        res: LLMCompletionResponse = await router.complete_with_tools(
            tier=tier,
            messages=messages,
            tools=tools,
            max_tokens=max_tokens,
            temperature=temperature,
            request_id=request_id,
        )
        return res
    res = await router.complete(
        LLMCompletionRequest(
            model=tier,
            messages=messages,
            tools=tools,
            max_tokens=max_tokens,
            temperature=temperature,
            request_id=request_id,
        )
    )
    return res


def _build_workflow(llm_router: LLMRouter | None = None) -> StateGraph[ReviewState]:
    """Construct the 7-node PR-review StateGraph."""
    settings = get_settings()
    logger = get_logger("app.agents.review_graph")
    router = llm_router or LLMRouter(settings=settings)

    async def fetch_pr_and_docs(state: ReviewState) -> dict[str, Any]:
        review_id = state.get("review_id") or str(uuid.uuid4())
        repo_url = state["repo_url"]
        pr_number = int(state["pr_number"])
        model_tier = state.get("model_tier") or settings.agent_default_review_tier
        use_sample = state.get("use_sample_fallback", True)

        local_diff = state.get("local_diff_text")
        if local_diff:
            base_payload = dict(state.get("pr_payload") or {})
            file_entries = [
                {
                    "filename": line[4:].strip().removeprefix("b/"),
                    "status": "modified",
                    "additions": 1,
                }
                for line in local_diff.splitlines()
                if line.startswith("+++ ") and line[4:].strip() != "/dev/null"
            ]
            pr_payload: dict[str, Any] = {
                "repo": str(base_payload.get("repo") or repo_url),
                "pr_number": pr_number,
                "title": str(base_payload.get("title") or "Local uncommitted diff"),
                "author": "local-watcher",
                "base_branch": "HEAD",
                "head_branch": str(base_payload.get("head_branch") or "HEAD"),
                "source": "local_watcher",
                "fallback_reason": None,
                "files": file_entries,
                "diff_text": local_diff,
            }
        else:
            pr_payload = await github_fetch_pr(
                repo_url=repo_url,
                pr_number=pr_number,
                use_sample_fallback=use_sample,
            )

        diff_source = str(pr_payload.get("source") or "github_api")
        fallback_reason = pr_payload.get("fallback_reason")

        diffs_coll = get_pr_diffs_collection(settings)
        insert_res = await diffs_coll.insert_one(
            {
                "review_id": review_id,
                "repo_url": repo_url,
                "pr_number": pr_number,
                "pr_payload": pr_payload,
                "created_at": datetime.now(UTC),
            }
        )
        mongo_diff_id = str(insert_res.inserted_id)

        factory = get_session_factory()
        review_uuid = uuid.UUID(review_id)
        async with factory() as session, session.begin():
            existing = await session.get(Review, review_uuid)
            if existing is None:
                session.add(
                    Review(
                        id=review_uuid,
                        repo_url=repo_url,
                        pr_number=pr_number,
                        status="in_progress",
                        model_tier=model_tier,
                        mongo_diff_id=mongo_diff_id,
                    )
                )
            else:
                existing.status = "in_progress"
                existing.mongo_diff_id = mongo_diff_id

        trace = list(state.get("node_trace", []))
        trace.append("fetch_pr_and_docs")
        return {
            "review_id": review_id,
            "model_tier": model_tier,
            "pr_payload": pr_payload,
            "diff_source": diff_source,
            "fallback_reason": fallback_reason,
            "mongo_diff_id": mongo_diff_id,
            "node_trace": trace,
        }

    async def index_and_retrieve_rag(state: ReviewState) -> dict[str, Any]:
        pr_payload = state.get("pr_payload", {})
        files = [str(f.get("filename", "")) for f in pr_payload.get("files", [])]
        title = str(pr_payload.get("title", ""))
        query = f"{title} {' '.join(files)}".strip() or "API authentication security policy"

        rag_res = await rag_query_repo_docs(repo_id="*", query=query)
        trace = list(state.get("node_trace", []))
        trace.append("index_and_retrieve_rag")
        return {
            "rag_citations": list(rag_res.get("chunks", [])),
            "rag_query": query,
            "node_trace": trace,
        }

    async def static_precheck(state: ReviewState) -> dict[str, Any]:
        pr_payload = state.get("pr_payload", {})
        diff_text = str(pr_payload.get("diff_text", ""))
        valid_entries = _extract_valid_diff_lines(diff_text)
        by_file: dict[str, list[tuple[int, str]]] = {}
        for fpath, line_num, line_text in valid_entries:
            by_file.setdefault(fpath, []).append((line_num, line_text))

        static_findings: list[dict[str, Any]] = []
        for file_path, entries in by_file.items():
            fragment = "\n".join(text for _, text in entries)
            res = run_static_code_checks(
                file_path=file_path, code=fragment, is_partial_diff=True
            )
            for finding in res.get("findings", []):
                enriched = dict(finding)
                frag_idx = max(0, min(len(entries) - 1, int(finding.get("line_number", 1)) - 1))
                true_line = entries[frag_idx][0] if entries else int(finding.get("line_number", 1))
                enriched["file_path"] = file_path
                enriched["line_number"] = true_line
                enriched["source"] = "static_precheck"
                static_findings.append(enriched)

        trace = list(state.get("node_trace", []))
        trace.append("static_precheck")
        return {
            "static_findings": static_findings,
            "files_scanned": len(by_file),
            "node_trace": trace,
        }

    async def llm_code_and_docs_review(state: ReviewState) -> dict[str, Any]:
        pr_payload = state.get("pr_payload", {})
        diff_text = str(pr_payload.get("diff_text", ""))
        rag_chunks = state.get("rag_citations", [])
        rag_context = (
            "\n\n".join(
                f"{c.get('citation_id', '')}: {c.get('content', '')}" for c in rag_chunks
            )
            or "No indexed documentation matched."
        )
        static_summary = json.dumps(state.get("static_findings", []), indent=2)
        tier = state.get("model_tier") or settings.agent_default_review_tier

        # 1. Code review prompt with LangChain ChatPromptTemplate + tool-calling loop
        code_spec = await get_prompt_template("code_review_v1")
        code_sys, code_user = render_prompt(
            code_spec,
            {
                "repo": str(pr_payload.get("repo", state["repo_url"])),
                "pr_number": state["pr_number"],
                "diff_text": diff_text,
                "rag_context": rag_context,
                "static_findings": static_summary,
            },
        )
        lc_prompt = ChatPromptTemplate.from_messages(
            [("system", "{sys_msg}"), ("human", "{user_msg}")]
        )
        formatted = lc_prompt.format_messages(sys_msg=code_sys, user_msg=code_user)
        lc_messages: list[LLMMessage] = [
            LLMMessage(
                role="system" if m.type == "system" else "user",
                content=str(m.content),
            )
            for m in formatted
        ]

        openai_tools = get_openai_tool_schemas()
        tool_call_trace: list[dict[str, Any]] = list(state.get("tool_call_trace", []))
        total_latency = 0.0
        total_cost = 0.0
        code_resp = await _call_router_with_tools(
            router,
            tier=tier,
            messages=lc_messages,
            tools=openai_tools,
            max_tokens=1024,
            temperature=0.0,
            request_id=state.get("review_id"),
        )
        total_latency += code_resp.latency_ms
        total_cost += code_resp.estimated_cost_usd

        for _round in range(3):
            if not code_resp.tool_calls:
                break
            lc_messages.append(
                LLMMessage(
                    role="assistant",
                    content=code_resp.content or "",
                    tool_calls=[
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments),
                            },
                        }
                        for tc in code_resp.tool_calls
                    ],
                )
            )
            for tc in code_resp.tool_calls:
                t_start = time.perf_counter()
                lc_tool = MERGEGUARD_LC_TOOL_MAP.get(tc.name)
                if lc_tool is None:
                    tool_result: Any = {"error": f"Unknown tool '{tc.name}'"}
                else:
                    try:
                        tool_result = await lc_tool.ainvoke(tc.arguments)
                    except Exception as tool_exc:
                        tool_result = {"error": str(tool_exc)}
                t_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                result_str = json.dumps(tool_result, default=str)
                tool_msg = ToolMessage(
                    content=result_str[:2000],
                    tool_call_id=tc.id,
                    name=tc.name,
                )
                tool_call_trace.append(
                    {
                        "tool_name": tc.name,
                        "args": tc.arguments,
                        "result_summary": str(tool_msg.content)[:240],
                        "latency_ms": t_ms,
                    }
                )
                lc_messages.append(
                    LLMMessage(
                        role="tool",
                        name=tc.name,
                        tool_call_id=tc.id,
                        content=str(tool_msg.content),
                    )
                )
            code_resp = await _call_router_with_tools(
                router,
                tier=tier,
                messages=lc_messages,
                tools=openai_tools,
                max_tokens=1024,
                temperature=0.0,
                request_id=state.get("review_id"),
            )
            total_latency += code_resp.latency_ms
            total_cost += code_resp.estimated_cost_usd

        if code_resp.provider == "offline":
            raw_llm_findings, docs_drift_findings = _synthesize_offline_findings(
                diff_text=diff_text,
                static_findings=state.get("static_findings", []),
                rag_chunks=rag_chunks,
            )
            resolved_model = "offline/deterministic-agent"
            telemetry_payload: dict[str, Any] = {
                "latency_ms": 0.0,
                "estimated_cost_usd": 0.0,
                "code_review_model": resolved_model,
                "docs_drift_model": resolved_model,
                "tool_calls_count": len(tool_call_trace),
            }
        else:
            raw_llm_findings = _parse_json_findings(code_resp.content, "findings")

            # 2. Docs drift prompt
            drift_spec = await get_prompt_template("docs_drift_v1")
            drift_sys, drift_user = render_prompt(
                drift_spec,
                {
                    "repo": str(pr_payload.get("repo", state["repo_url"])),
                    "pr_number": state["pr_number"],
                    "diff_text": diff_text,
                    "rag_context": rag_context,
                },
            )
            drift_resp = await _call_router_with_tools(
                router,
                tier=drift_spec.default_tier,
                messages=[
                    LLMMessage(role="system", content=drift_sys),
                    LLMMessage(role="user", content=drift_user),
                ],
                max_tokens=768,
                temperature=0.0,
                request_id=state.get("review_id"),
            )
            docs_drift_findings = _parse_json_findings(drift_resp.content, "drift_findings")
            total_latency = round(total_latency + drift_resp.latency_ms, 2)
            total_cost = round(total_cost + drift_resp.estimated_cost_usd, 8)
            resolved_model = f"{code_resp.provider}/{code_resp.model_id}"
            telemetry_payload = {
                "latency_ms": total_latency,
                "estimated_cost_usd": total_cost,
                "code_review_model": resolved_model,
                "docs_drift_model": f"{drift_resp.provider}/{drift_resp.model_id}",
                "tool_calls_count": len(tool_call_trace),
            }

        trace = list(state.get("node_trace", []))
        trace.append("llm_code_and_docs_review")
        return {
            "raw_llm_findings": raw_llm_findings,
            "docs_drift_findings": docs_drift_findings,
            "tool_call_trace": tool_call_trace,
            "resolved_model_id": resolved_model,
            "telemetry": telemetry_payload,
            "node_trace": trace,
        }

    async def hallucination_and_eval_guard(state: ReviewState) -> dict[str, Any]:
        pr_payload = state.get("pr_payload", {})
        diff_text = str(pr_payload.get("diff_text", ""))
        allowed_citations = {
            str(c.get("citation_id", ""))
            for c in state.get("rag_citations", [])
            if c.get("citation_id")
        }

        hallucination_flags = 0
        reasons: list[str] = []
        verified_llm: list[dict[str, Any]] = []

        combined_llm = [
            *[{**f, "source": "llm_code_review"} for f in state.get("raw_llm_findings", [])],
            *[{**f, "source": "llm_docs_drift"} for f in state.get("docs_drift_findings", [])],
        ]

        for finding in combined_llm:
            cited_file = str(finding.get("file_path", ""))
            try:
                cited_line = int(finding.get("line_number", 0))
            except (TypeError, ValueError):
                cited_line = 0

            if settings.agent_strict_line_verification:
                line_check = verify_diff_line_numbers(
                    diff_text=diff_text,
                    cited_file=cited_file,
                    cited_line=cited_line,
                )
                if not line_check["valid"]:
                    hallucination_flags += 1
                    reasons.append(
                        f"Invalid diff line {cited_file}:{cited_line} ({line_check['reason']})"
                    )
                    continue

            doc_citation = str(finding.get("doc_citation", "")).strip()
            if doc_citation and doc_citation not in allowed_citations:
                hallucination_flags += 1
                reasons.append(f"Ungrounded doc_citation '{doc_citation}'")
                continue

            verified_llm.append(finding)

        verified_static: list[dict[str, Any]] = []
        for finding in state.get("static_findings", []):
            cited_file = str(finding.get("file_path", ""))
            try:
                cited_line = int(finding.get("line_number", 0))
            except (TypeError, ValueError):
                cited_line = 0
            if settings.agent_strict_line_verification and diff_text.strip():
                line_check = verify_diff_line_numbers(
                    diff_text=diff_text,
                    cited_file=cited_file,
                    cited_line=cited_line,
                )
                if not line_check["valid"]:
                    hallucination_flags += 1
                    reasons.append(
                        f"Invalid diff line {cited_file}:{cited_line} ({line_check['reason']})"
                    )
                    continue
            verified_static.append(finding)

        deduped: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, int, str]] = set()
        for item in [*verified_static, *verified_llm]:
            norm = _normalize_finding(item)
            dedupe_key = (
                str(norm.get("file_path", "")),
                int(norm.get("line_number", 0)),
                str(norm.get("rule_id") or norm.get("category") or ""),
            )
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            deduped.append(norm)
            if len(deduped) >= settings.agent_max_findings:
                break
        merged = deduped
        normalized_tool_trace = [
            _normalize_tool_trace_entry(e)
            for e in state.get("tool_call_trace", [])
            if isinstance(e, dict)
        ]

        telemetry = state.get("telemetry", {})
        factory = get_session_factory()
        review_uuid = uuid.UUID(state["review_id"])
        async with factory() as session, session.begin():
            review = await session.get(Review, review_uuid)
            if review is not None:
                review.total_findings = len(merged)
                review.hallucination_flags = hallucination_flags
                review.resolved_model_id = state.get("resolved_model_id")
                review.latency_ms = float(telemetry.get("latency_ms", 0.0))
                review.estimated_cost_usd = float(telemetry.get("estimated_cost_usd", 0.0))

        trace = list(state.get("node_trace", []))
        trace.append("hallucination_and_eval_guard")

        traces_coll = get_agent_traces_collection(settings)
        await traces_coll.update_one(
            {"review_id": state["review_id"]},
            {
                "$set": {
                    "review_id": state["review_id"],
                    "thread_id": state["thread_id"],
                    "resolved_model_id": state.get("resolved_model_id"),
                    "verified_findings": merged,
                    "tool_call_trace": normalized_tool_trace,
                    "hallucination_flags": hallucination_flags,
                    "hallucination_reasons": reasons,
                    "diff_source": state.get("diff_source", "github_api"),
                    "fallback_reason": state.get("fallback_reason"),
                    "trigger_source": state.get("trigger_source", "manual"),
                    "telemetry": telemetry,
                    "node_trace": trace,
                    "updated_at": datetime.now(UTC),
                }
            },
            upsert=True,
        )

        return {
            "verified_findings": merged,
            "tool_call_trace": normalized_tool_trace,
            "hallucination_flags": hallucination_flags,
            "hallucination_reasons": reasons,
            "node_trace": trace,
        }

    async def generate_fix_patch(state: ReviewState) -> dict[str, Any]:
        verified = state.get("verified_findings", [])
        prior_errors = state.get("patch_validation_errors", [])
        human_feedback = str(state.get("human_feedback", "")).strip()
        revision_count = int(state.get("revision_count", 0))
        tier = state.get("model_tier") or settings.agent_default_review_tier

        findings_text = "\n".join(
            f"- {f.get('file_path')}:{f.get('line_number')}: {f.get('message')} "
            f"(fix: {f.get('suggested_fix', '')})"
            for f in verified[:5]
        )
        error_feedback = (
            f"\nPrevious patch failed validation with errors: {prior_errors}. Fix them."
            if prior_errors
            else ""
        )
        critique_feedback = (
            f"\nHuman reviewer requested revision (#{revision_count}): {human_feedback}"
            if human_feedback
            else ""
        )
        patch_resp = await _call_router_with_tools(
            router,
            tier=tier,
            messages=[
                LLMMessage(
                    role="system",
                    content=(
                        "Generate a clean, syntactically valid Python code-fix patch "
                        "addressing verified findings. Avoid hardcoded secrets and unsafe sinks."
                    ),
                ),
                LLMMessage(
                    role="user",
                    content=(
                        f"Verified findings:\n{findings_text}{error_feedback}{critique_feedback}"
                    ),
                ),
            ],
            max_tokens=512,
            temperature=0.0,
            request_id=state.get("review_id"),
        )

        stripped_patch = patch_resp.content.strip()
        if patch_resp.provider == "offline" or not stripped_patch or stripped_patch == "{}":
            fixes = [
                str(f.get("suggested_fix", "")).strip()
                for f in verified
                if f.get("suggested_fix")
            ]
            base_patch = (
                "\n\n".join(fixes)
                if fixes
                else "import os\nAPP_SECRET = os.environ.get(\"APP_SECRET\", \"\")\n"
            )
            if human_feedback:
                safe_note = human_feedback.replace("\n", " ")[:120]
                proposed_patch = f"# Revision #{revision_count} ({safe_note})\n{base_patch}"
            else:
                proposed_patch = base_patch
        else:
            proposed_patch = patch_resp.content.strip()

        history = list(state.get("revision_history", []))
        history.append(
            {
                "revision": revision_count,
                "trigger": "human_revise" if human_feedback else "initial_or_reflexion",
                "feedback": human_feedback or "; ".join(prior_errors),
                "patch_preview": proposed_patch[:240],
            }
        )

        trace = list(state.get("node_trace", []))
        trace.append("generate_fix_patch")
        return {
            "proposed_patch": proposed_patch,
            "revision_history": history,
            "node_trace": trace,
        }

    async def validate_fix_patch(state: ReviewState) -> dict[str, Any]:
        patch_code = state.get("proposed_patch", "")
        errors: list[str] = []

        # Strip markdown fences if present before AST/security validation
        cleaned_code = patch_code.strip()
        if cleaned_code.startswith("```"):
            lines = cleaned_code.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned_code = "\n".join(lines)

        try:
            ast.parse(cleaned_code)
        except SyntaxError as exc:
            errors.append(f"SYNTAX_ERROR at line {exc.lineno}: {exc.msg}")

        scan_res = lc_run_static_security_scan.invoke(
            {"file_path": "proposed_fix.py", "code": cleaned_code}
        )
        if not scan_res.get("passed", True):
            for finding in scan_res.get("findings", []):
                errors.append(
                    f"{finding.get('rule_id', 'SECURITY')}: {finding.get('message', '')}"
                )

        passed = len(errors) == 0
        retry_count = int(state.get("patch_retry_count", 0))
        if not passed:
            retry_count += 1

        trace = list(state.get("node_trace", []))
        trace.append("validate_fix_patch")

        traces_coll = get_agent_traces_collection(settings)
        await traces_coll.update_one(
            {"review_id": state["review_id"]},
            {
                "$set": {
                    "proposed_patch": patch_code,
                    "patch_validation_passed": passed,
                    "patch_retry_count": retry_count,
                    "patch_validation_errors": errors,
                    "tool_call_trace": state.get("tool_call_trace", []),
                    "node_trace": trace,
                    "updated_at": datetime.now(UTC),
                }
            },
            upsert=True,
        )

        return {
            "patch_validation_passed": passed,
            "patch_retry_count": retry_count,
            "patch_validation_errors": errors,
            "node_trace": trace,
        }

    def _route_after_patch_validation(state: ReviewState) -> str:
        if not state.get("patch_validation_passed", True) and state.get("patch_retry_count", 0) < 2:
            return "generate_fix_patch"
        return "hitl_approval_gate"

    async def hitl_approval_gate(state: ReviewState) -> dict[str, Any]:
        review_uuid = uuid.UUID(state["review_id"])
        thread_id = state["thread_id"]
        factory = get_session_factory()

        async with factory() as session, session.begin():
            existing = (
                await session.execute(
                    select(HitlQueueItem).where(HitlQueueItem.thread_id == thread_id)
                )
            ).scalar_one_or_none()
            if existing is None:
                item = HitlQueueItem(
                    review_id=review_uuid,
                    thread_id=thread_id,
                    status="pending",
                )
                session.add(item)
                await session.flush()
                hitl_item_id = str(item.id)
            else:
                hitl_item_id = str(existing.id)

            review = await session.get(Review, review_uuid)
            if review is not None:
                review.status = "paused_for_human"

        traces_coll = get_agent_traces_collection(settings)
        current_node_trace = list(state.get("node_trace", []))
        if "hitl_approval_gate" not in current_node_trace:
            current_node_trace.append("hitl_approval_gate")
        await traces_coll.update_one(
            {"review_id": state["review_id"]},
            {
                "$set": {
                    "resolved_model_id": state.get("resolved_model_id"),
                    "tool_call_trace": state.get("tool_call_trace", []),
                    "node_trace": current_node_trace,
                    "revision_count": int(state.get("revision_count", 0)),
                    "revision_history": state.get("revision_history", []),
                    "diff_source": state.get("diff_source", "github_api"),
                    "fallback_reason": state.get("fallback_reason"),
                    "trigger_source": state.get("trigger_source", "manual"),
                    "updated_at": datetime.now(UTC),
                }
            },
            upsert=True,
        )

        human_payload = interrupt(
            {
                "review_id": state["review_id"],
                "hitl_item_id": hitl_item_id,
                "thread_id": thread_id,
                "verified_findings": state.get("verified_findings", []),
                "hallucination_flags": state.get("hallucination_flags", 0),
                "proposed_patch": state.get("proposed_patch", ""),
                "patch_validation_passed": state.get("patch_validation_passed", True),
                "tool_call_trace": state.get("tool_call_trace", []),
                "revision_count": int(state.get("revision_count", 0)),
            }
        )

        decision_data = human_payload if isinstance(human_payload, dict) else {}
        decision = str(decision_data.get("decision", "rejected")).strip().lower()
        reviewer_note = str(decision_data.get("reviewer_note", ""))
        approval_token = str(decision_data.get("approval_token", ""))

        trace = list(state.get("node_trace", []))
        trace.append("hitl_approval_gate")
        result_state: dict[str, Any] = {
            "hitl_item_id": hitl_item_id,
            "hitl_decision": decision,
            "reviewer_note": reviewer_note,
            "approval_token": approval_token,
            "node_trace": trace,
        }
        if decision == "revise":
            result_state["revision_count"] = int(state.get("revision_count", 0)) + 1
            result_state["human_feedback"] = reviewer_note
            result_state["patch_retry_count"] = 0
            result_state["patch_validation_errors"] = []
        return result_state

    def _route_after_hitl_gate(state: ReviewState) -> str:
        if state.get("hitl_decision") == "revise":
            return "generate_fix_patch"
        return "execute_approved_action"

    async def execute_approved_action(state: ReviewState) -> dict[str, Any]:
        review_uuid = uuid.UUID(state["review_id"])
        thread_id = state["thread_id"]
        decision = state.get("hitl_decision", "rejected")
        reviewer_note = state.get("reviewer_note", "")
        factory = get_session_factory()

        if decision == "approved":
            token = state.get("approval_token") or f"hitl_{secrets.token_urlsafe(24)}"
            async with factory() as session, session.begin():
                item = (
                    await session.execute(
                        select(HitlQueueItem).where(HitlQueueItem.thread_id == thread_id)
                    )
                ).scalar_one_or_none()
                if item is not None:
                    item.status = "approved"
                    item.approval_token = token
                    item.reviewer_note = reviewer_note
                    item.decided_at = datetime.now(UTC)

            comments = [
                {
                    "path": str(f.get("file_path", "")),
                    "line": int(f.get("line_number", 1) or 1),
                    "body": f"[{f.get('severity', 'medium')}] {f.get('message', '')}",
                }
                for f in state.get("verified_findings", [])
            ]
            action_result = await github_post_approved_review(
                repo_url=state["repo_url"],
                pr_number=int(state["pr_number"]),
                comments=comments,
                approval_token=token,
            )
            final_status = "completed"
        else:
            token = ""
            async with factory() as session, session.begin():
                item = (
                    await session.execute(
                        select(HitlQueueItem).where(HitlQueueItem.thread_id == thread_id)
                    )
                ).scalar_one_or_none()
                if item is not None:
                    item.status = "rejected"
                    item.reviewer_note = reviewer_note
                    item.decided_at = datetime.now(UTC)
            action_result = {"status": "skipped_rejected", "posted_count": 0}
            final_status = "rejected"

        async with factory() as session, session.begin():
            review = await session.get(Review, review_uuid)
            if review is not None:
                review.status = final_status

        trace = list(state.get("node_trace", []))
        trace.append("execute_approved_action")

        traces_coll = get_agent_traces_collection(settings)
        await traces_coll.update_one(
            {"review_id": state["review_id"]},
            {
                "$set": {
                    "review_id": state["review_id"],
                    "thread_id": thread_id,
                    "final_status": final_status,
                    "node_trace": trace,
                    "verified_findings": state.get("verified_findings", []),
                    "hallucination_flags": state.get("hallucination_flags", 0),
                    "hallucination_reasons": state.get("hallucination_reasons", []),
                    "telemetry": state.get("telemetry", {}),
                    "action_result": action_result,
                    "created_at": datetime.now(UTC),
                }
            },
            upsert=True,
        )
        logger.info(
            "review_workflow_finished",
            review_id=state["review_id"],
            final_status=final_status,
            findings=len(state.get("verified_findings", [])),
        )
        return {
            "approval_token": token,
            "final_status": final_status,
            "action_result": action_result,
            "node_trace": trace,
        }

    builder: StateGraph[ReviewState] = StateGraph(ReviewState)
    builder.add_node("fetch_pr_and_docs", fetch_pr_and_docs)
    builder.add_node("index_and_retrieve_rag", index_and_retrieve_rag)
    builder.add_node("static_precheck", static_precheck)
    builder.add_node("llm_code_and_docs_review", llm_code_and_docs_review)
    builder.add_node("hallucination_and_eval_guard", hallucination_and_eval_guard)
    builder.add_node("generate_fix_patch", generate_fix_patch)
    builder.add_node("validate_fix_patch", validate_fix_patch)
    builder.add_node("hitl_approval_gate", hitl_approval_gate)
    builder.add_node("execute_approved_action", execute_approved_action)

    builder.add_edge(START, "fetch_pr_and_docs")
    builder.add_edge("fetch_pr_and_docs", "index_and_retrieve_rag")
    builder.add_edge("index_and_retrieve_rag", "static_precheck")
    builder.add_edge("static_precheck", "llm_code_and_docs_review")
    builder.add_edge("llm_code_and_docs_review", "hallucination_and_eval_guard")
    builder.add_edge("hallucination_and_eval_guard", "generate_fix_patch")
    builder.add_edge("generate_fix_patch", "validate_fix_patch")
    builder.add_conditional_edges(
        "validate_fix_patch",
        _route_after_patch_validation,
        {
            "generate_fix_patch": "generate_fix_patch",
            "hitl_approval_gate": "hitl_approval_gate",
        },
    )
    builder.add_conditional_edges(
        "hitl_approval_gate",
        _route_after_hitl_gate,
        {
            "generate_fix_patch": "generate_fix_patch",
            "execute_approved_action": "execute_approved_action",
        },
    )
    builder.add_edge("execute_approved_action", END)
    return builder


@asynccontextmanager
async def get_compiled_review_graph(
    llm_router: LLMRouter | None = None,
) -> AsyncIterator[CompiledStateGraph[Any, Any, Any, Any]]:
    """Compile the PR-review StateGraph with a durable AsyncPostgresSaver checkpointer."""
    settings = get_settings()
    builder = _build_workflow(llm_router=llm_router)
    async with AsyncPostgresSaver.from_conn_string(
        settings.postgres_checkpoint_dsn
    ) as checkpointer:
        await checkpointer.setup()
        yield builder.compile(checkpointer=checkpointer)
