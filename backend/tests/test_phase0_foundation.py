"""Phase 0 foundation verification tests."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.logging import bind_request_id, clear_request_context, configure_logging, get_logger

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_APP_DIR = REPO_ROOT / "backend" / "app"

FORBIDDEN_MODEL_PATTERN = re.compile(
    r"(?i)\b("
    r"gpt-3\.5|gpt-4|gpt-5|"
    r"claude-3|claude-4|"
    r"gemini-1\.5|gemini-2\.0|gemini-2\.5|"
    r"llama-3"
    r")"
)


def test_python_311_and_venv() -> None:
    """Confirm tests are running under Python 3.11 inside an active virtual environment."""
    assert sys.version_info[:2] == (3, 11), f"Expected Python 3.11, got {sys.version}"
    assert sys.prefix != sys.base_prefix, "Expected active .venv (sys.prefix == sys.base_prefix)"


def test_gitignore_blocks_secrets_and_prompts() -> None:
    """Verify .gitignore blocks secrets, .venv, and prompt files while tracking .env.example."""
    ignored_paths = [".env", ".venv/", "prompts/test.prompt.md", "01.prompt.md"]
    for path in ignored_paths:
        result = subprocess.run(
            ["git", "check-ignore", "-q", path],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"Expected '{path}' to be ignored by git"

    example_result = subprocess.run(
        ["git", "check-ignore", "-q", ".env.example"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert example_result.returncode == 1, "Expected '.env.example' NOT to be ignored by git"


def test_no_hardcoded_llm_model_names() -> None:
    """Scan backend/app/**/*.py for hardcoded vendor LLM model identifiers."""
    violations: list[str] = []
    for py_file in sorted(BACKEND_APP_DIR.rglob("*.py")):
        lines = py_file.read_text(encoding="utf-8").splitlines()
        for line_no, line in enumerate(lines, start=1):
            match = FORBIDDEN_MODEL_PATTERN.search(line)
            if match:
                rel_path = py_file.relative_to(REPO_ROOT)
                violations.append(f"{rel_path}:{line_no}: matched '{match.group(0)}'")

    assert not violations, "Hardcoded LLM model names found:\n" + "\n".join(violations)


def test_settings_load_and_mask_secrets() -> None:
    """Verify Settings loads defaults, ignores placeholders, and masks secrets in repr."""
    placeholder_settings = Settings(
        _env_file=None,
        gemini_api_key="YOUR_GEMINI_API_KEY",  # type: ignore[arg-type]
        openai_api_key="YOUR_OPENAI_API_KEY",  # type: ignore[arg-type]
        anthropic_api_key="",  # type: ignore[arg-type]
        openrouter_api_key=None,
    )
    assert placeholder_settings.default_model_tier == "tier:lightweight"
    assert placeholder_settings.configured_providers() == []

    secret_value = "sk-test-secret-value-987654"
    active_settings = Settings(
        _env_file=None,
        openai_api_key=secret_value,  # type: ignore[arg-type]
        gemini_api_key="YOUR_GEMINI_API_KEY",  # type: ignore[arg-type]
    )
    assert active_settings.configured_providers() == ["openai"]
    assert secret_value not in repr(active_settings)


def test_structured_logger_initializes(capsys: pytest.CaptureFixture[str]) -> None:
    """Verify structlog emits valid JSON with event, timestamp, level, and request_id."""
    clear_request_context()
    configure_logging("INFO")
    bind_request_id("req-phase0-check")
    logger = get_logger("phase0.test")
    logger.info("phase0_logger_ready", component="logging")
    clear_request_context()

    captured = capsys.readouterr()
    lines = [line for line in captured.out.strip().splitlines() if line.strip()]
    assert lines, "Expected at least one log line on stdout"

    payload = json.loads(lines[-1])
    assert payload["event"] == "phase0_logger_ready"
    assert "timestamp" in payload
    assert payload["level"] == "info"
    assert payload["request_id"] == "req-phase0-check"
