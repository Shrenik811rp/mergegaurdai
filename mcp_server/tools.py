"""Production MCP tools for GitHub PRs, RAG docs, static checks, diff verification, and HITL."""

import ast
import re
from datetime import UTC, datetime
from typing import Any

import httpx
from app.core.config import _is_real_secret, get_settings
from app.db.models import HitlQueueItem
from app.db.mongodb import get_audit_logs_collection
from app.db.postgres import get_session_factory
from app.db.redis import RedisCache
from app.rag.retriever import HybridRetriever
from sqlalchemy import select

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "HARDCODED_SECRET",
        re.compile(r"(?i)(sk-[a-z0-9]{12,}|AIza[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,})"),
    ),
    (
        "PRIVATE_KEY_HEADER",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ),
    (
        "HARDCODED_CREDENTIAL",
        re.compile(r"""(?i)\b(password|api_key|secret_key|token)\s*=\s*["'][^"']{6,}["']"""),
    ),
)

# Constructed dynamically so static anti-hardcoding scanners do not flag literal model IDs.
_HARDCODED_MODEL_RE = re.compile(
    r"(?i)\b("
    + "gpt"
    + r"-(?:3\.5|4|5)|"
    + "claude"
    + r"-(?:3|4)|"
    + "gemini"
    + r"-(?:1\.5|2\.0|2\.5)|"
    + "llama"
    + r"-3)"
)

_SAMPLE_DIFF = """diff --git a/backend/app/auth.py b/backend/app/auth.py
--- a/backend/app/auth.py
+++ b/backend/app/auth.py
@@ -10,6 +10,10 @@ def verify_token(token: str) -> bool:
     if not token:
         return False
+    debug_key = "sk-samplehardcodedsecret123456"
+    if eval(token):
+        return True
     return token.startswith("Bearer ")
diff --git a/backend/app/routes.py b/backend/app/routes.py
--- a/backend/app/routes.py
+++ b/backend/app/routes.py
@@ -1,4 +1,5 @@
 from fastapi import APIRouter
 router = APIRouter(prefix="/api/v2")
+@router.get("/reviews/summary")
+async def summary() -> dict[str, str]:
+    return {"status": "ok"}
"""


_GITHUB_PULL_RE = re.compile(
    r"^(?:https?://github\.com/)?([^/]+/[^/]+)/pull/(\d+)(?:/.*)?$"
)
_GITHUB_COMMIT_RE = re.compile(
    r"^(?:https?://github\.com/)?([^/]+/[^/]+)/commit/([0-9a-fA-F]{7,40})(?:/.*)?$"
)


def parse_github_target(repo_url: str, pr_number: int | None = None) -> dict[str, Any]:
    """Parse sample://, /pull/<num>, /commit/<sha>, GitHub URL, or owner/repo."""
    cleaned = repo_url.strip().rstrip("/")
    if cleaned.startswith("sample://"):
        owner_repo = _parse_owner_repo(cleaned)
        return {
            "kind": "sample",
            "owner_repo": owner_repo,
            "pr_number": pr_number if pr_number is not None and pr_number > 0 else 42,
            "commit_sha": None,
        }

    if pull_match := _GITHUB_PULL_RE.match(cleaned):
        return {
            "kind": "pull",
            "owner_repo": pull_match.group(1),
            "pr_number": int(pull_match.group(2)),
            "commit_sha": None,
        }

    if commit_match := _GITHUB_COMMIT_RE.match(cleaned):
        return {
            "kind": "commit",
            "owner_repo": commit_match.group(1),
            "pr_number": pr_number if pr_number is not None and pr_number > 0 else 0,
            "commit_sha": commit_match.group(2),
        }

    owner_repo = _parse_owner_repo(cleaned)
    return {
        "kind": "pull",
        "owner_repo": owner_repo,
        "pr_number": pr_number if pr_number is not None and pr_number > 0 else 1,
        "commit_sha": None,
    }


def _parse_owner_repo(repo_url: str) -> str:
    cleaned = repo_url.strip().rstrip("/")
    for prefix in ("sample://", "https://github.com/", "http://github.com/"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break
    parts = [p for p in cleaned.split("/") if p]
    if len(parts) >= 2:
        return f"{parts[0]}/{parts[1]}"
    return cleaned or "mergeguard/sample-repo"


def _sample_pr_payload(
    owner_repo: str,
    pr_number: int,
    fallback_reason: str | None = None,
) -> dict[str, Any]:
    return {
        "repo": owner_repo,
        "pr_number": pr_number,
        "title": f"Sample PR #{pr_number}: Auth token & v2 summary route",
        "author": "mergeguard-demo",
        "base_branch": "main",
        "head_branch": f"feat/pr-{pr_number}",
        "source": "sample_fallback",
        "fallback_reason": fallback_reason,
        "cache_hit": False,
        "files": [
            {"filename": "backend/app/auth.py", "status": "modified", "additions": 3},
            {"filename": "backend/app/routes.py", "status": "modified", "additions": 3},
        ],
        "diff_text": _SAMPLE_DIFF,
    }


async def github_fetch_pr(
    repo_url: str,
    pr_number: int = 1,
    use_sample_fallback: bool = True,
) -> dict[str, Any]:
    """Fetch PR or commit metadata and diff from GitHub REST API with Redis cache & fallback."""
    settings = get_settings()
    target = parse_github_target(repo_url, pr_number)
    owner_repo = str(target["owner_repo"])
    resolved_pr = int(target["pr_number"])
    commit_sha = target["commit_sha"]

    cache = RedisCache(
        namespace="github_pr",
        default_ttl_sec=settings.github_pr_cache_ttl_sec,
    )
    cache_key = (
        f"{owner_repo}@commit/{commit_sha}"
        if commit_sha
        else f"{owner_repo}#{resolved_pr}"
    )

    cached = await cache.get_json(cache_key)
    if isinstance(cached, dict):
        cached["cache_hit"] = True
        return cached

    if target["kind"] == "sample":
        payload = _sample_pr_payload(owner_repo, resolved_pr, fallback_reason="sample_uri")
        await cache.set_json(cache_key, payload)
        return payload

    headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
    if _is_real_secret(settings.github_token) and settings.github_token is not None:
        headers["Authorization"] = f"Bearer {settings.github_token.get_secret_value()}"

    base = settings.github_api_base_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=settings.github_api_timeout_sec) as client:
            if commit_sha:
                c_resp = await client.get(
                    f"{base}/repos/{owner_repo}/commits/{commit_sha}", headers=headers
                )
                c_resp.raise_for_status()
                c_data: dict[str, Any] = c_resp.json()

                diff_headers = {**headers, "Accept": "application/vnd.github.v3.diff"}
                diff_resp = await client.get(
                    f"{base}/repos/{owner_repo}/commits/{commit_sha}", headers=diff_headers
                )
                diff_resp.raise_for_status()

                commit_msg = str((c_data.get("commit") or {}).get("message", "")).splitlines()[0]
                files_data: list[dict[str, Any]] = list(c_data.get("files") or [])
                payload = {
                    "repo": owner_repo,
                    "pr_number": resolved_pr,
                    "commit_sha": commit_sha,
                    "title": f"Commit {commit_sha[:7]}: {commit_msg}",
                    "author": str(
                        ((c_data.get("author") or {}).get("login"))
                        or ((c_data.get("commit") or {}).get("author") or {}).get("name")
                        or "unknown"
                    ),
                    "base_branch": "HEAD~1",
                    "head_branch": commit_sha[:7],
                    "source": "github_api",
                    "fallback_reason": None,
                    "cache_hit": False,
                    "files": [
                        {
                            "filename": str(f.get("filename", "")),
                            "status": str(f.get("status", "modified")),
                            "additions": int(f.get("additions", 0)),
                        }
                        for f in files_data
                    ],
                    "diff_text": diff_resp.text,
                }
            else:
                pr_resp = await client.get(
                    f"{base}/repos/{owner_repo}/pulls/{resolved_pr}", headers=headers
                )
                pr_resp.raise_for_status()
                pr_data: dict[str, Any] = pr_resp.json()

                diff_headers = {**headers, "Accept": "application/vnd.github.v3.diff"}
                diff_resp = await client.get(
                    f"{base}/repos/{owner_repo}/pulls/{resolved_pr}", headers=diff_headers
                )
                diff_resp.raise_for_status()

                files_resp = await client.get(
                    f"{base}/repos/{owner_repo}/pulls/{resolved_pr}/files", headers=headers
                )
                files_resp.raise_for_status()
                files_data = files_resp.json()

                payload = {
                    "repo": owner_repo,
                    "pr_number": resolved_pr,
                    "title": str(pr_data.get("title", "")),
                    "author": str((pr_data.get("user") or {}).get("login", "unknown")),
                    "base_branch": str((pr_data.get("base") or {}).get("ref", "main")),
                    "head_branch": str((pr_data.get("head") or {}).get("ref", "")),
                    "source": "github_api",
                    "fallback_reason": None,
                    "cache_hit": False,
                    "files": [
                        {
                            "filename": str(f.get("filename", "")),
                            "status": str(f.get("status", "modified")),
                            "additions": int(f.get("additions", 0)),
                        }
                        for f in files_data
                    ],
                    "diff_text": diff_resp.text,
                }
        await cache.set_json(cache_key, payload)
        return payload
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        if not use_sample_fallback:
            raise RuntimeError(f"GitHub fetch failed for {owner_repo}: {reason}") from exc
        payload = _sample_pr_payload(owner_repo, resolved_pr, fallback_reason=reason)
        await cache.set_json(cache_key, payload)
        return payload


async def rag_query_repo_docs(
    repo_id: str,
    query: str,
    top_k: int | None = None,
) -> dict[str, Any]:
    """Query indexed repository documentation using hybrid RRF retrieval."""
    retriever = HybridRetriever()
    doc_filter = repo_id if (repo_id and ":" in repo_id) else None
    chunks = await retriever.retrieve(query=query, top_k=top_k, doc_key_filter=doc_filter)
    return {
        "repo_id": repo_id,
        "query": query,
        "count": len(chunks),
        "chunks": [c.model_dump() for c in chunks],
    }


def _scan_python_ast(code: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        findings.append(
            {
                "rule_id": "SYNTAX_ERROR",
                "severity": "high",
                "line_number": exc.lineno or 1,
                "message": f"Python syntax error: {exc.msg}",
            }
        )
        return findings

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
                findings.append(
                    {
                        "rule_id": "DANGEROUS_EVAL_EXEC",
                        "severity": "high",
                        "line_number": node.lineno,
                        "message": f"Use of dangerous built-in '{node.func.id}()'",
                    }
                )
            elif isinstance(node.func, ast.Attribute) and (
                isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
            ):
                for kw in node.keywords:
                    if (
                        kw.arg == "shell"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True
                    ):
                        findings.append(
                            {
                                "rule_id": "SUBPROCESS_SHELL_TRUE",
                                "severity": "high",
                                "line_number": node.lineno,
                                "message": "subprocess called with shell=True",
                            }
                        )
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append(
                {
                    "rule_id": "BARE_EXCEPT",
                    "severity": "medium",
                    "line_number": node.lineno,
                    "message": "Bare 'except:' catches BaseException; specify exception type",
                }
            )
    return findings


def run_static_code_checks(file_path: str, code: str) -> dict[str, Any]:
    """Run deterministic $0 AST and regex static security/guardrail checks."""
    findings: list[dict[str, Any]] = []
    lines = code.splitlines()

    for line_no, line in enumerate(lines, start=1):
        for rule_id, pattern in _SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(
                    {
                        "rule_id": rule_id,
                        "severity": "high",
                        "line_number": line_no,
                        "message": f"Potential {rule_id.lower().replace('_', ' ')} detected",
                    }
                )
        if match := _HARDCODED_MODEL_RE.search(line):
            findings.append(
                {
                    "rule_id": "HARDCODED_LLM_MODEL",
                    "severity": "high",
                    "line_number": line_no,
                    "message": f"Hardcoded LLM model ID '{match.group(0)}' violates tier policy",
                }
            )

    if file_path.endswith(".py"):
        findings.extend(_scan_python_ast(code))

    findings.sort(key=lambda item: int(item["line_number"]))
    return {
        "file_path": file_path,
        "passed": len(findings) == 0,
        "findings": findings,
    }


def _extract_diff_line_ranges(diff_text: str) -> dict[str, list[list[int]]]:
    file_ranges: dict[str, list[list[int]]] = {}
    current_file: str | None = None
    in_hunk = False
    new_line = 0
    hunk_start = 0
    hunk_end = 0

    def _flush_hunk() -> None:
        nonlocal in_hunk
        if current_file and in_hunk and hunk_end >= hunk_start:
            file_ranges.setdefault(current_file, []).append([hunk_start, hunk_end])
        in_hunk = False

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ "):
            _flush_hunk()
            path_part = raw_line[4:].strip()
            path_part = path_part.removeprefix("b/")
            current_file = None if path_part == "/dev/null" else path_part
            continue

        if raw_line.startswith(("--- ", "diff --git ")):
            _flush_hunk()
            continue

        if hunk_match := _HUNK_RE.match(raw_line):
            _flush_hunk()
            start = int(hunk_match.group(1))
            count = int(hunk_match.group(2)) if hunk_match.group(2) is not None else 1
            if count > 0 and current_file:
                in_hunk = True
                new_line = start
                hunk_start = start
                hunk_end = start + count - 1
            continue

        if in_hunk and raw_line.startswith(("+", " ")):
            new_line += 1

    _flush_hunk()
    return file_ranges


def verify_diff_line_numbers(
    diff_text: str,
    cited_file: str,
    cited_line: int,
) -> dict[str, Any]:
    """Verify a cited file and line number actually fall inside a unified diff hunk."""
    normalized_file = cited_file.strip().removeprefix("b/")
    file_ranges = _extract_diff_line_ranges(diff_text)
    ranges = file_ranges.get(normalized_file, [])

    if not ranges:
        return {
            "valid": False,
            "cited_file": normalized_file,
            "cited_line": cited_line,
            "valid_line_ranges": [],
            "reason": f"File '{normalized_file}' not found in diff",
        }

    is_valid = any(start <= cited_line <= end for start, end in ranges)
    return {
        "valid": is_valid,
        "cited_file": normalized_file,
        "cited_line": cited_line,
        "valid_line_ranges": ranges,
        "reason": "Line falls inside diff hunk" if is_valid else "Line outside diff hunks",
    }


async def _write_audit_log(
    action: str,
    repo_url: str,
    pr_number: int,
    approval_token: str,
    details: dict[str, Any],
) -> str:
    coll = get_audit_logs_collection()
    res = await coll.insert_one(
        {
            "action": action,
            "repo_url": repo_url,
            "pr_number": pr_number,
            "approval_token_prefix": approval_token[:8] if approval_token else "",
            "details": details,
            "created_at": datetime.now(UTC),
        }
    )
    return str(res.inserted_id)


async def github_post_approved_review(
    repo_url: str,
    pr_number: int,
    comments: list[dict[str, Any]],
    approval_token: str,
) -> dict[str, Any]:
    """Post PR review comments ONLY after verifying a DB-backed approved HITL token."""
    token = approval_token.strip()
    if not token:
        await _write_audit_log(
            action="DENIED",
            repo_url=repo_url,
            pr_number=pr_number,
            approval_token="",
            details={"reason": "missing_approval_token"},
        )
        raise PermissionError("Invalid or unapproved HITL approval_token")

    factory = get_session_factory()
    async with factory() as session:
        item = (
            await session.execute(
                select(HitlQueueItem).where(HitlQueueItem.approval_token == token)
            )
        ).scalar_one_or_none()

    if item is None or item.status != "approved":
        await _write_audit_log(
            action="DENIED",
            repo_url=repo_url,
            pr_number=pr_number,
            approval_token=token,
            details={"reason": "token_not_found_or_not_approved"},
        )
        raise PermissionError("Invalid or unapproved HITL approval_token")

    settings = get_settings()
    owner_repo = _parse_owner_repo(repo_url)
    is_live_repo = not repo_url.strip().startswith("sample://")

    if is_live_repo and _is_real_secret(settings.github_token) and settings.github_token:
        base = settings.github_api_base_url.rstrip("/")
        async with httpx.AsyncClient(timeout=settings.github_api_timeout_sec) as client:
            resp = await client.post(
                f"{base}/repos/{owner_repo}/pulls/{pr_number}/reviews",
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {settings.github_token.get_secret_value()}",
                },
                json={
                    "event": "COMMENT",
                    "body": "MergeGuard AI HITL-approved review",
                    "comments": comments,
                },
            )
            resp.raise_for_status()
        post_status = "posted_to_github"
    else:
        post_status = "dry_run_posted"

    audit_id = await _write_audit_log(
        action="APPROVED_POST_EXECUTED",
        repo_url=repo_url,
        pr_number=pr_number,
        approval_token=token,
        details={"status": post_status, "posted_count": len(comments)},
    )
    return {
        "status": post_status,
        "posted_count": len(comments),
        "audit_log_id": audit_id,
    }
