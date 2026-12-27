"""Custom FastMCP server exposing MergeGuard AI tools and read-only resources."""

import json
from typing import Any

from app.core.config import get_settings
from app.db.models import EvalRun
from app.db.mongodb import get_prompt_templates_collection
from app.db.postgres import get_session_factory
from app.services.model_registry import ModelRegistryService
from mcp.server.fastmcp import FastMCP
from sqlalchemy import func, select

from mcp_server.tools import (
    github_fetch_pr,
    github_post_approved_review,
    rag_query_repo_docs,
    run_static_code_checks,
    verify_diff_line_numbers,
)

_settings = get_settings()
mcp = FastMCP(
    "mergeguard-mcp",
    host=_settings.mcp_server_host,
    port=_settings.mcp_server_port,
)


@mcp.tool()
async def tool_github_fetch_pr(
    repo_url: str, pr_number: int, use_sample_fallback: bool = True
) -> dict[str, Any]:
    """Fetch PR metadata and diff with Redis caching and sample fallback."""
    return await github_fetch_pr(
        repo_url=repo_url, pr_number=pr_number, use_sample_fallback=use_sample_fallback
    )


@mcp.tool()
async def tool_rag_query_repo_docs(
    repo_id: str, query: str, top_k: int | None = None
) -> dict[str, Any]:
    """Query indexed repository documentation with hybrid RRF retrieval."""
    return await rag_query_repo_docs(repo_id=repo_id, query=query, top_k=top_k)


@mcp.tool()
def tool_run_static_code_checks(file_path: str, code: str) -> dict[str, Any]:
    """Run deterministic $0 AST and regex static checks on a source file."""
    return run_static_code_checks(file_path=file_path, code=code)


@mcp.tool()
def tool_verify_diff_line_numbers(
    diff_text: str, cited_file: str, cited_line: int
) -> dict[str, Any]:
    """Verify a cited file and line number fall inside a valid diff hunk."""
    return verify_diff_line_numbers(
        diff_text=diff_text, cited_file=cited_file, cited_line=cited_line
    )


@mcp.tool()
async def tool_github_post_approved_review(
    repo_url: str,
    pr_number: int,
    comments: list[dict[str, Any]],
    approval_token: str,
) -> dict[str, Any]:
    """Post approved PR comments only when backed by a verified HITL token."""
    return await github_post_approved_review(
        repo_url=repo_url,
        pr_number=pr_number,
        comments=comments,
        approval_token=approval_token,
    )


@mcp.resource("mergeguard://prompts/{template_name}")
async def get_prompt_resource(template_name: str) -> str:
    """Return the latest version of a standardized prompt template from MongoDB."""
    coll = get_prompt_templates_collection()
    doc = await coll.find_one(
        {"name": template_name},
        sort=[("version", -1)],
    )
    if doc is None:
        return json.dumps({"status": "not_found", "template_name": template_name})

    doc_copy = {k: str(v) if k == "_id" else v for k, v in doc.items()}
    return json.dumps({"status": "ok", "template": doc_copy}, default=str)


@mcp.resource("mergeguard://models/active-tiers")
async def get_active_tiers_resource() -> str:
    """Return live dynamic capability-tier resolution from ModelRegistryService."""
    registry = ModelRegistryService()
    snapshot = await registry.get_snapshot()
    return json.dumps(
        {
            "status": snapshot.status,
            "discovered_at": snapshot.discovered_at.isoformat(),
            "active_providers": snapshot.active_providers,
            "tiers": {k: v.model_dump() for k, v in snapshot.tiers.items()},
        },
        default=str,
    )


@mcp.resource("mergeguard://evals/latest-summary")
async def get_evals_summary_resource() -> str:
    """Return aggregated metrics across Postgres eval_runs."""
    factory = get_session_factory()
    async with factory() as session:
        row = (
            await session.execute(
                select(
                    func.count(EvalRun.id),
                    func.avg(EvalRun.faithfulness_score),
                    func.avg(EvalRun.hallucination_rate),
                    func.avg(EvalRun.context_precision),
                )
            )
        ).one()
        passed_count = (
            await session.execute(
                select(func.count(EvalRun.id)).where(EvalRun.passed.is_(True))
            )
        ).scalar_one()

    total = int(row[0] or 0)
    return json.dumps(
        {
            "total_runs": total,
            "avg_faithfulness": round(float(row[1] or 0.0), 4),
            "avg_hallucination_rate": round(float(row[2] or 0.0), 4),
            "avg_context_precision": round(float(row[3] or 0.0), 4),
            "pass_rate": round((passed_count / total) if total > 0 else 0.0, 4),
        }
    )


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
