"""Phase 4 tests for all 5 FastMCP tools and 3 read-only MCP resources."""

import json
import uuid
from datetime import UTC, datetime

import pytest
from app.db.models import DocChunk, HitlQueueItem, Review
from app.db.mongodb import get_audit_logs_collection, get_raw_docs_collection
from app.db.postgres import get_session_factory
from app.db.redis import RedisCache
from app.rag.ingest import DocumentIngestor
from sqlalchemy import delete

from mcp_server.server import (
    get_active_tiers_resource,
    get_evals_summary_resource,
    get_prompt_resource,
)
from mcp_server.tools import (
    github_fetch_pr,
    github_post_approved_review,
    rag_query_repo_docs,
    run_static_code_checks,
    verify_diff_line_numbers,
)


async def test_github_fetch_pr_sample_fallback_and_redis_cache() -> None:
    """Verify sample:// PR fetch returns fallback payload on call 1 and Redis cache hit on call 2."""
    repo = f"sample://mergeguard/demo-{uuid.uuid4().hex[:6]}"
    pr_num = 101
    cache = RedisCache(namespace="github_pr")
    owner_repo = repo.removeprefix("sample://")
    cache_key = f"{owner_repo}#{pr_num}"

    try:
        res1 = await github_fetch_pr(repo, pr_num)
        assert res1["source"] == "sample_fallback"
        assert res1["cache_hit"] is False
        assert res1["pr_number"] == pr_num
        assert len(res1["files"]) >= 1
        assert "diff --git" in res1["diff_text"]

        res2 = await github_fetch_pr(repo, pr_num)
        assert res2["cache_hit"] is True
        assert res2["diff_text"] == res1["diff_text"]
    finally:
        await cache.delete(cache_key)


async def test_rag_query_repo_docs_returns_formatted_citations() -> None:
    """Verify rag_query_repo_docs retrieves chunks with [filename §section, chunk_N] tags."""
    doc_key = f"test:mcp_rag:{uuid.uuid4().hex[:8]}"
    ingestor = DocumentIngestor()
    try:
        await ingestor.ingest_document(
            doc_key,
            "API_SPEC.md",
            "# API Spec\n\n## Auth\nInvalid bearer tokens return `ERR_AUTH_401`.\n",
        )
        res = await rag_query_repo_docs(repo_id=doc_key, query="ERR_AUTH_401", top_k=3)
        assert res["count"] >= 1
        top = res["chunks"][0]
        assert "ERR_AUTH_401" in top["content"]
        assert top["citation_id"].startswith("[API_SPEC.md §")
        assert ", chunk_" in top["citation_id"]
    finally:
        await get_raw_docs_collection().delete_many({"doc_key": doc_key})
        factory = get_session_factory()
        async with factory() as session, session.begin():
            await session.execute(delete(DocChunk).where(DocChunk.doc_key == doc_key))


def test_run_static_code_checks_catches_secrets_eval_and_hardcoded_models() -> None:
    """Verify static analyzer flags secrets, eval(), and hardcoded LLM model IDs."""
    vulnerable_code = (
        'api_key = "sk-supersecretkeyvalue123456"\n'
        'MODEL = "gpt-4o"\n'
        "def run(x: str) -> object:\n"
        "    return eval(x)\n"
    )
    bad = run_static_code_checks("backend/app/bad.py", vulnerable_code)
    assert bad["passed"] is False
    rule_ids = {f["rule_id"] for f in bad["findings"]}
    assert "HARDCODED_SECRET" in rule_ids
    assert "HARDCODED_LLM_MODEL" in rule_ids
    assert "DANGEROUS_EVAL_EXEC" in rule_ids

    clean_code = (
        "def add(a: int, b: int) -> int:\n"
        "    return a + b\n"
    )
    good = run_static_code_checks("backend/app/clean.py", clean_code)
    assert good["passed"] is True
    assert good["findings"] == []


def test_verify_diff_line_numbers_catches_hallucinated_lines() -> None:
    """Verify diff line checker accepts in-hunk lines and rejects hallucinated lines/files."""
    diff = (
        "diff --git a/backend/app/auth.py b/backend/app/auth.py\n"
        "--- a/backend/app/auth.py\n"
        "+++ b/backend/app/auth.py\n"
        "@@ -10,4 +10,6 @@ def verify(tok: str) -> bool:\n"
        "     if not tok:\n"
        "         return False\n"
        "+    return True\n"
    )
    ok = verify_diff_line_numbers(diff, "backend/app/auth.py", 12)
    assert ok["valid"] is True
    assert ok["valid_line_ranges"] == [[10, 15]]

    bad_line = verify_diff_line_numbers(diff, "backend/app/auth.py", 999)
    assert bad_line["valid"] is False

    bad_file = verify_diff_line_numbers(diff, "backend/app/missing.py", 10)
    assert bad_file["valid"] is False


async def test_github_post_approved_review_enforces_hitl_token() -> None:
    """Verify HITL token gate blocks bogus/pending tokens and logs approved posts."""
    repo = f"sample://mergeguard/hitl-{uuid.uuid4().hex[:6]}"
    pr_num = 77
    review_id = uuid.uuid4()
    thread_id = f"thr-{uuid.uuid4().hex[:10]}"
    pending_token = f"tok-pending-{uuid.uuid4().hex[:8]}"
    approved_token = f"tok-approved-{uuid.uuid4().hex[:8]}"
    factory = get_session_factory()

    async with factory() as session, session.begin():
        session.add(
            Review(
                id=review_id,
                repo_url=repo,
                pr_number=pr_num,
                status="paused_for_human",
                model_tier="tier:lightweight",
            )
        )
        session.add(
            HitlQueueItem(
                review_id=review_id,
                thread_id=thread_id,
                status="pending",
                approval_token=pending_token,
            )
        )

    try:
        # 1. Bogus token -> PermissionError + DENIED audit log
        with pytest.raises(PermissionError):
            await github_post_approved_review(repo, pr_num, [{"body": "hi"}], "bogus-token")

        # 2. Pending (unapproved) token -> PermissionError
        with pytest.raises(PermissionError):
            await github_post_approved_review(repo, pr_num, [{"body": "hi"}], pending_token)

        denied_log = await get_audit_logs_collection().find_one(
            {"repo_url": repo, "action": "DENIED"}
        )
        assert denied_log is not None

        # 3. Approve in DB -> succeeds with dry_run_posted + APPROVED_POST_EXECUTED log
        async with factory() as session, session.begin():
            item = (
                await session.get(HitlQueueItem, (await session.execute(
                    __import__("sqlalchemy").select(HitlQueueItem.id).where(
                        HitlQueueItem.thread_id == thread_id
                    )
                )).scalar_one())
            )
            assert item is not None
            item.status = "approved"
            item.approval_token = approved_token
            item.decided_at = datetime.now(UTC)

        post_res = await github_post_approved_review(
            repo,
            pr_num,
            [{"path": "backend/app/auth.py", "line": 12, "body": "Fix eval()"}],
            approved_token,
        )
        assert post_res["status"] == "dry_run_posted"
        assert post_res["posted_count"] == 1
        assert post_res["audit_log_id"]

        exec_log = await get_audit_logs_collection().find_one(
            {"repo_url": repo, "action": "APPROVED_POST_EXECUTED"}
        )
        assert exec_log is not None
    finally:
        await get_audit_logs_collection().delete_many({"repo_url": repo})
        async with factory() as session, session.begin():
            await session.execute(delete(Review).where(Review.id == review_id))


async def test_mcp_resources_return_valid_json() -> None:
    """Verify all 3 read-only MCP resources return valid JSON payloads."""
    prompt_json = json.loads(await get_prompt_resource("nonexistent_template"))
    assert prompt_json["status"] == "not_found"

    tiers_json = json.loads(await get_active_tiers_resource())
    assert "tiers" in tiers_json
    assert "status" in tiers_json

    evals_json = json.loads(await get_evals_summary_resource())
    assert "total_runs" in evals_json
    assert "avg_faithfulness" in evals_json
    assert "pass_rate" in evals_json
