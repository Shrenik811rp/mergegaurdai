"""Unit tests for cloud deployment configs, DB URL normalization, and Git tracking."""

import json
import subprocess
from pathlib import Path

import yaml

from app.core.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]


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
