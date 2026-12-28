"""Offline-safe unit tests for GitHub fetch resilience, ETag cache, cooldown, and auth status."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from mcp_server.tools import GitHubFetchError, github_fetch_pr  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402


class _FakeRedis:
    """In-memory async Redis stub for offline unit tests."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.store[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self.store:
                del self.store[key]
                removed += 1
        return removed

    async def scan_iter(self, match: str = "*") -> Any:
        prefix = match.rstrip("*")
        for key in list(self.store.keys()):
            if key.startswith(prefix):
                yield key


_SAMPLE_PUBLIC_DIFF = """diff --git a/fastapi/routing.py b/fastapi/routing.py
--- a/fastapi/routing.py
+++ b/fastapi/routing.py
@@ -10,2 +10,4 @@ def get_route_handler():
+    # added check
+    return True
"""


@pytest.mark.asyncio
async def test_403_rate_limit_triggers_public_diff_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When api.github.com returns 403 rate-limit, public .diff endpoint supplies the diff."""
    monkeypatch.setenv("GITHUB_TOKEN", "YOUR_GITHUB_TOKEN")
    get_settings.cache_clear()
    fake_redis = _FakeRedis()
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.host == "api.github.com":
            return httpx.Response(
                403,
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(time.time()) + 600),
                },
                json={"message": "API rate limit exceeded"},
            )
        if request.url.host == "github.com" and str(request.url).endswith("/pull/1.diff"):
            return httpx.Response(200, text=_SAMPLE_PUBLIC_DIFF)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    payload = await asyncio.wait_for(
        github_fetch_pr(
            "https://github.com/fastapi/fastapi/pull/1",
            1,
            use_sample_fallback=False,
            transport=transport,
            redis_client=fake_redis,
        ),
        timeout=10,
    )

    assert payload["source"] == "github_diff_fallback"
    assert payload["files"] == [
        {"filename": "fastapi/routing.py", "status": "modified", "additions": 2}
    ]
    assert any("github.com/fastapi/fastapi/pull/1.diff" in u for u in seen_urls)


@pytest.mark.asyncio
async def test_both_rest_and_diff_403_sets_cooldown_and_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If both REST and .diff fail on rate limit, raise clean GitHubFetchError and set cooldown."""
    monkeypatch.setenv("GITHUB_TOKEN", "")
    get_settings.cache_clear()
    fake_redis = _FakeRedis()
    api_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal api_calls
        if request.url.host == "api.github.com":
            api_calls += 1
            return httpx.Response(
                403,
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(time.time()) + 900),
                },
                json={"message": "API rate limit exceeded"},
            )
        return httpx.Response(403, text="rate limited")

    transport = httpx.MockTransport(handler)

    with pytest.raises(GitHubFetchError) as exc_info:
        await asyncio.wait_for(
            github_fetch_pr(
                "https://github.com/fastapi/fastapi/pull/2",
                2,
                use_sample_fallback=False,
                transport=transport,
                redis_client=fake_redis,
            ),
            timeout=10,
        )

    err = exc_info.value
    assert err.code == "github_rate_limited"
    assert "GITHUB_TOKEN" in err.user_message
    assert "resets in" in err.user_message
    assert "HTTPStatusError" not in err.user_message
    assert "github:rate_limit:until" in fake_redis.store
    assert api_calls == 1

    # Second call should fail fast from Redis cooldown without hitting api.github.com again
    with pytest.raises(GitHubFetchError) as exc_info_2:
        await asyncio.wait_for(
            github_fetch_pr(
                "https://github.com/fastapi/fastapi/pull/3",
                3,
                use_sample_fallback=False,
                transport=transport,
                redis_client=fake_redis,
            ),
            timeout=10,
        )

    assert exc_info_2.value.code == "github_rate_limited"
    assert api_calls == 1


@pytest.mark.asyncio
async def test_etag_304_not_modified_returns_cached_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ETag conditional request returning 304 Not Modified reuses cached PR payload."""
    monkeypatch.setenv("GITHUB_TOKEN", "YOUR_GITHUB_TOKEN")
    get_settings.cache_clear()
    fake_redis = _FakeRedis()
    seen_if_none_match: list[str | None] = []
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        url_str = str(request.url)
        if url_str.endswith("/pulls/10"):
            seen_if_none_match.append(request.headers.get("if-none-match"))
            if request.headers.get("if-none-match") == '"etag-v1"':
                return httpx.Response(304)
            if request.headers.get("accept") == "application/vnd.github.v3.diff":
                return httpx.Response(200, text=_SAMPLE_PUBLIC_DIFF)
            return httpx.Response(
                200,
                headers={"ETag": '"etag-v1"'},
                json={
                    "title": "PR #10",
                    "user": {"login": "octocat"},
                    "base": {"ref": "main"},
                    "head": {"ref": "feat/etag"},
                },
            )
        if url_str.endswith("/pulls/10/files"):
            return httpx.Response(
                200,
                json=[{"filename": "fastapi/routing.py", "status": "modified", "additions": 2}],
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    first = await asyncio.wait_for(
        github_fetch_pr(
            "https://github.com/fastapi/fastapi/pull/10",
            10,
            use_sample_fallback=False,
            transport=transport,
            redis_client=fake_redis,
        ),
        timeout=10,
    )
    assert first["etag"] == '"etag-v1"'
    assert first["cache_hit"] is False

    second = await asyncio.wait_for(
        github_fetch_pr(
            "https://github.com/fastapi/fastapi/pull/10",
            10,
            use_sample_fallback=False,
            force_revalidate=True,
            transport=transport,
            redis_client=fake_redis,
        ),
        timeout=10,
    )
    assert second["cache_hit"] is True
    assert second["title"] == "PR #10"
    assert '"etag-v1"' in seen_if_none_match
    assert call_count == 4


@pytest.mark.asyncio
async def test_503_retries_while_404_does_not_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Transient 503 retries and succeeds on attempt 2; 404 fails immediately without retry."""
    monkeypatch.setenv("GITHUB_RETRY_ATTEMPTS", "2")
    get_settings.cache_clear()
    fake_redis = _FakeRedis()
    pr_attempts = 0
    not_found_attempts = 0

    async def fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", fast_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal pr_attempts, not_found_attempts
        url_str = str(request.url)
        if url_str.endswith("/pulls/20"):
            if request.headers.get("accept") == "application/vnd.github.v3.diff":
                return httpx.Response(200, text=_SAMPLE_PUBLIC_DIFF)
            pr_attempts += 1
            if pr_attempts == 1:
                return httpx.Response(503, json={"message": "Service unavailable"})
            return httpx.Response(
                200,
                json={
                    "title": "PR #20",
                    "user": {"login": "octocat"},
                    "base": {"ref": "main"},
                    "head": {"ref": "feat/retry"},
                },
            )
        if url_str.endswith("/pulls/20/files"):
            return httpx.Response(
                200,
                json=[{"filename": "fastapi/routing.py", "status": "modified", "additions": 2}],
            )
        if url_str.endswith("/pulls/999"):
            not_found_attempts += 1
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)

    ok = await asyncio.wait_for(
        github_fetch_pr(
            "https://github.com/fastapi/fastapi/pull/20",
            20,
            use_sample_fallback=False,
            transport=transport,
            redis_client=fake_redis,
        ),
        timeout=10,
    )
    assert ok["title"] == "PR #20"
    assert pr_attempts == 2

    with pytest.raises(GitHubFetchError) as exc_info:
        await asyncio.wait_for(
            github_fetch_pr(
                "https://github.com/fastapi/fastapi/pull/999",
                999,
                use_sample_fallback=False,
                transport=transport,
                redis_client=fake_redis,
            ),
            timeout=10,
        )
    assert exc_info.value.code == "github_not_found"
    assert not_found_attempts == 1


def test_github_auth_mode_and_health_ready_never_leak_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """github_auth_mode classifies placeholder vs real token, and /health/ready never leaks it."""
    assert Settings(github_token=None).github_auth_mode() == "unauthenticated"
    assert Settings(github_token=SecretStr("")).github_auth_mode() == "unauthenticated"
    placeholder_settings = Settings(github_token=SecretStr("YOUR_GITHUB_TOKEN"))
    assert placeholder_settings.github_auth_mode() == "unauthenticated"

    secret_val = "ghp_superSecretTokenValue1234567890"
    assert Settings(github_token=SecretStr(secret_val)).github_auth_mode() == "token"

    monkeypatch.setenv("GITHUB_TOKEN", secret_val)
    get_settings.cache_clear()

    from app.api import health as health_mod
    from app.main import app

    async def ok_pg() -> dict[str, str]:
        return {"status": "healthy", "pgvector": "healthy"}

    async def ok_dep() -> dict[str, str]:
        return {"status": "healthy"}

    monkeypatch.setattr(health_mod, "check_postgres_health", ok_pg)
    monkeypatch.setattr(health_mod, "check_mongo_health", ok_dep)
    monkeypatch.setattr(health_mod, "check_redis_health", ok_dep)
    monkeypatch.setattr(health_mod, "check_model_registry_health", ok_dep)

    client = TestClient(app)
    resp = client.get("/health/ready")
    assert resp.status_code == 200
    body_text = json.dumps(resp.json())
    assert secret_val not in body_text
    assert resp.json()["dependencies"]["github"] == {"auth_mode": "token"}
