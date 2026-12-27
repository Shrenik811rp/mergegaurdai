"""Static zero-hardcoding guardrails for backend/app/, mcp_server/, evals/, and frontend/src/."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_APP_DIR = REPO_ROOT / "backend" / "app"
MCP_SERVER_DIR = REPO_ROOT / "mcp_server"
MCP_TESTS_DIR = MCP_SERVER_DIR / "tests"
EVALS_DIR = REPO_ROOT / "evals"
EVALS_MLRUNS_DIR = EVALS_DIR / "mlruns"
FRONTEND_SRC_DIR = REPO_ROOT / "frontend" / "src"
CONFIG_FILE = BACKEND_APP_DIR / "core" / "config.py"

FORBIDDEN_MODEL_PATTERN = re.compile(
    r"(?i)\b("
    r"gpt-3\.5|gpt-4|gpt-5|"
    r"claude-3|claude-4|"
    r"gemini-1\.5|gemini-2\.0|gemini-2\.5|"
    r"llama-3"
    r")"
)

FORBIDDEN_DB_URL_PATTERN = re.compile(
    r"(?i)(postgresql(\+asyncpg)?://|mongodb://|redis://)"
)

FORBIDDEN_LOCALHOST_PATTERN = re.compile(r"(?i)\b(localhost|127\.0\.0\.1)\b")


def test_no_hardcoded_models_urls_or_localhost() -> None:
    """Fail if backend, mcp_server, evals, or frontend/src hardcode models, URLs, or hosts."""
    violations: list[str] = []

    scan_files: list[Path] = sorted(BACKEND_APP_DIR.rglob("*.py"))
    if MCP_SERVER_DIR.exists():
        for py_file in sorted(MCP_SERVER_DIR.rglob("*.py")):
            if MCP_TESTS_DIR in py_file.parents:
                continue
            scan_files.append(py_file)

    if EVALS_DIR.exists():
        for eval_file in sorted(EVALS_DIR.rglob("*")):
            if not eval_file.is_file():
                continue
            if EVALS_MLRUNS_DIR in eval_file.parents or eval_file.name == "MODEL_LIMITATIONS.md":
                continue
            if eval_file.suffix in {".py", ".yaml", ".yml", ".jsonl"}:
                scan_files.append(eval_file)

    if FRONTEND_SRC_DIR.exists():
        for ts_file in sorted(FRONTEND_SRC_DIR.rglob("*")):
            if ts_file.is_file() and ts_file.suffix in {".ts", ".tsx"}:
                scan_files.append(ts_file)

    for target_file in scan_files:
        rel_path = target_file.relative_to(REPO_ROOT)
        lines = target_file.read_text(encoding="utf-8").splitlines()
        is_config = target_file.resolve() == CONFIG_FILE.resolve()

        for line_no, line in enumerate(lines, start=1):
            if match := FORBIDDEN_MODEL_PATTERN.search(line):
                violations.append(f"{rel_path}:{line_no}: hardcoded model '{match.group(0)}'")
            if match := FORBIDDEN_DB_URL_PATTERN.search(line):
                violations.append(
                    f"{rel_path}:{line_no}: hardcoded DB/cache URL '{match.group(0)}'"
                )
            if (
                not is_config
                and target_file.suffix in {".py", ".ts", ".tsx"}
                and (match := FORBIDDEN_LOCALHOST_PATTERN.search(line))
            ):
                violations.append(f"{rel_path}:{line_no}: hardcoded host '{match.group(0)}'")

    assert not violations, "Hardcoding violations found:\n" + "\n".join(violations)
