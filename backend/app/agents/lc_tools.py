"""LangChain (@tool / StructuredTool) wrappers bridging MergeGuard to FastMCP & REST APIs."""

import sys
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, Field

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from mcp_server.tools import (  # noqa: E402
    github_fetch_pr,
    rag_query_repo_docs,
    run_static_code_checks,
    verify_diff_line_numbers,
)


class FetchGitHubPRInput(BaseModel):
    """Input schema for fetching a GitHub PR payload and unified diff."""

    repo_url: str = Field(description="GitHub repository URL, owner/repo, or sample:// URI")
    pr_number: int = Field(ge=1, description="Pull request number")


class QueryTechnicalDocsInput(BaseModel):
    """Input schema for hybrid pgvector + tsvector RAG documentation lookup."""

    repo_id: str = Field(description="Repository identifier or doc_key prefix (e.g. sample)")
    query: str = Field(min_length=1, description="Natural-language documentation query")
    top_k: int = Field(default=5, ge=1, le=20, description="Number of chunks to retrieve")


class RunStaticSecurityScanInput(BaseModel):
    """Input schema for AST and regex static security/code scanning."""

    file_path: str = Field(description="File path being analyzed")
    code: str = Field(description="Source code content to scan")


class VerifyDiffLineInput(BaseModel):
    """Input schema for verifying a cited file and line number against a unified diff."""

    diff_text: str = Field(description="Unified diff text")
    cited_file: str = Field(description="File path cited in the finding")
    cited_line: int = Field(ge=1, description="1-indexed line number in the new file")


@tool("lc_fetch_github_pr", args_schema=FetchGitHubPRInput)
async def lc_fetch_github_pr(repo_url: str, pr_number: int) -> dict[str, Any]:
    """Fetch a GitHub PR diff and metadata via REST API, Redis cache, or sample fallback."""
    return await github_fetch_pr(
        repo_url=repo_url,
        pr_number=pr_number,
        use_sample_fallback=True,
    )


@tool("lc_query_technical_docs", args_schema=QueryTechnicalDocsInput)
async def lc_query_technical_docs(
    repo_id: str,
    query: str,
    top_k: int = 5,
) -> dict[str, Any]:
    """Query indexed technical documentation using hybrid pgvector + tsvector RRF retrieval."""
    return await rag_query_repo_docs(repo_id=repo_id, query=query, top_k=top_k)


@tool("lc_run_static_security_scan", args_schema=RunStaticSecurityScanInput)
def lc_run_static_security_scan(file_path: str, code: str) -> dict[str, Any]:
    """Run deterministic Python AST and regex security checks on a source file."""
    return run_static_code_checks(file_path=file_path, code=code)


@tool("lc_verify_diff_line", args_schema=VerifyDiffLineInput)
def lc_verify_diff_line(
    diff_text: str,
    cited_file: str,
    cited_line: int,
) -> dict[str, Any]:
    """Verify that a cited file path and line number belong to a valid hunk in the unified diff."""
    return verify_diff_line_numbers(
        diff_text=diff_text,
        cited_file=cited_file,
        cited_line=cited_line,
    )


MERGEGUARD_LC_TOOLS: list[BaseTool] = [
    lc_fetch_github_pr,
    lc_query_technical_docs,
    lc_run_static_security_scan,
    lc_verify_diff_line,
]

MERGEGUARD_LC_TOOL_MAP: dict[str, BaseTool] = {
    t.name: t for t in MERGEGUARD_LC_TOOLS
}


def get_openai_tool_schemas() -> list[dict[str, Any]]:
    """Generate OpenAI-compatible JSON tool schemas dynamically from LangChain tools."""
    return [dict(convert_to_openai_tool(t)) for t in MERGEGUARD_LC_TOOLS]
