"""Unit tests for cloud deployment configs, DB URL normalization, and Git tracking."""

import asyncio
import hashlib
import hmac
import json
import subprocess
import sys
from pathlib import Path

import httpx
import yaml

from app.api.webhooks import verify_github_signature
from app.core.config import Settings
from app.core.logging import format_exception_for_log, redact_secrets
from app.services.llm_router import LLMCompletionRequest, LLMMessage, LLMRouter
from app.services.model_discovery import DiscoveredModel
from app.services.model_registry import ModelRegistryService

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server.tools import parse_github_target  # noqa: E402
from scripts.watch_local import compute_diff_hash  # noqa: E402


def test_neon_postgres_url_normalization() -> None:
    """Verify Neon postgresql:// URLs with sslmode/channel_binding normalize cleanly."""
    neon_url = (
        "postgresql://user:pass@ep-cool-host.us-east-2.aws.neon.tech/mergeguard"
        "?sslmode=require&channel_binding=require"
    )
    settings = Settings(DATABASE_URL=neon_url)  # type: ignore[call-arg]
    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert "ssl=require" in settings.database_url
    assert "sslmode=" not in settings.database_url
    assert "channel_binding=" not in settings.database_url

    assert settings.postgres_checkpoint_dsn.startswith("postgresql://")
    assert "+asyncpg" not in settings.postgres_checkpoint_dsn
    assert "sslmode=require" in settings.postgres_checkpoint_dsn


def test_atlas_mongodb_srv_passthrough() -> None:
    """Verify MongoDB Atlas mongodb+srv:// URL passes through without port mangling."""
    atlas_url = "mongodb+srv://user:pass@cluster0.example.mongodb.net/mergeguard?retryWrites=true"
    settings = Settings(MONGODB_URL=atlas_url)  # type: ignore[call-arg]
    assert settings.mongodb_url == atlas_url
    assert ":27017" not in settings.mongodb_url


def test_cors_origins_comma_separated_parsing() -> None:
    """Verify CORS_ORIGINS env var parses comma-separated HTTPS origins."""
    settings = Settings(
        CORS_ORIGINS="https://mergeguard.vercel.app, https://preview.vercel.app"  # type: ignore[call-arg]
    )
    assert settings.cors_allowed_origins == [
        "https://mergeguard.vercel.app",
        "https://preview.vercel.app",
    ]


def test_prompts_tracked_and_deploy_manifests_valid() -> None:
    """Verify backend/app/prompts/ is not gitignored and vercel.json / render.yaml parse."""
    templates_dir = REPO_ROOT / "backend" / "app" / "prompts" / "templates"
    yaml_files = list(templates_dir.glob("*.yaml"))
    assert len(yaml_files) >= 3

    ignored_check = subprocess.run(
        ["git", "check-ignore", "backend/app/prompts/registry.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ignored_check.returncode == 1

    vercel_cfg = json.loads((REPO_ROOT / "frontend" / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["rewrites"][0]["destination"] == "/index.html"

    render_cfg = yaml.safe_load((REPO_ROOT / "render.yaml").read_text(encoding="utf-8"))
    assert render_cfg["services"][0]["dockerfilePath"] == "./backend/Dockerfile"
    assert render_cfg["services"][0]["dockerContext"] == "."


async def test_gemini_uses_header_not_query_key_and_redacts_timeout_logs() -> None:
    """Verify Gemini requests send x-goog-api-key header (never ?key=) and log ReadTimeout."""
    captured_urls: list[str] = []
    captured_headers: list[dict[str, str]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        captured_headers.append(dict(request.headers))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
                "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 1},
            },
        )

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        settings = Settings(GEMINI_API_KEY="AIzaFakeTestKeyForUnitCheck")  # type: ignore[call-arg]
        registry = ModelRegistryService(settings=settings, http_client=client)
        router = LLMRouter(registry=registry, settings=settings, http_client=client)
        candidate = DiscoveredModel(
            provider="gemini",
            model_id="gemini-flash-test",
            canonical_id="gemini/gemini-flash-test",
            modality="chat",
            context_window=32000,
        )
        await asyncio.wait_for(
            router._call_gemini(
                client,
                candidate,
                LLMCompletionRequest(
                    model="tier:lightweight",
                    messages=[LLMMessage(role="user", content="hi")],
                ),
            ),
            timeout=10,
        )
        await asyncio.wait_for(registry.smoke_test_model(candidate), timeout=10)

    assert len(captured_urls) == 2
    for url, headers in zip(captured_urls, captured_headers, strict=True):
        assert "key=" not in url
        assert headers.get("x-goog-api-key") == "AIzaFakeTestKeyForUnitCheck"

    empty_timeout = httpx.ReadTimeout("")
    assert format_exception_for_log(empty_timeout) == "ReadTimeout"
    assert (
        redact_secrets("https://example.test/v1/models?key=SECRET123&alt=json")
        == "https://example.test/v1/models?key=REDACTED&alt=json"
    )


def test_parse_github_target_variants() -> None:
    """Verify parse_github_target handles /pull/, /commit/, owner/repo, and sample://."""
    pull = parse_github_target("https://github.com/fastapi/fastapi/pull/17048")
    assert pull["kind"] == "pull"
    assert pull["owner_repo"] == "fastapi/fastapi"
    assert pull["pr_number"] == 17048

    commit = parse_github_target(
        "https://github.com/Shrenik811rp/mergegaurdai/commit/552e27d0212983cbe69879b54cb7b82149292746"
    )
    assert commit["kind"] == "commit"
    assert commit["owner_repo"] == "Shrenik811rp/mergegaurdai"
    assert commit["commit_sha"] == "552e27d0212983cbe69879b54cb7b82149292746"

    short = parse_github_target("octocat/hello-world", 7)
    assert short["kind"] == "pull"
    assert short["owner_repo"] == "octocat/hello-world"
    assert short["pr_number"] == 7

    sample = parse_github_target("sample://mergeguard/demo")
    assert sample["kind"] == "sample"
    assert sample["pr_number"] == 42


def test_webhook_hmac_and_watch_local_dedup() -> None:
    """Verify HMAC-SHA256 webhook verification and watch_local diff hash deduplication."""
    secret = "whsec_test_secret_123"
    body = b'{"action":"opened","number":1}'
    good_sig = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    assert verify_github_signature(secret, body, good_sig) is True
    assert verify_github_signature(secret, body, "sha256=deadbeef") is False
    assert verify_github_signature(secret, body, None) is False

    h1 = compute_diff_hash("diff --git a/a.py b/a.py\n+x = 1\n")
    h2 = compute_diff_hash("diff --git a/a.py b/a.py\n+x = 1\n")
    h3 = compute_diff_hash("diff --git a/a.py b/a.py\n+x = 2\n")
    assert h1 == h2
    assert h1 != h3
