"""Phase 7 tests for golden dataset, Ragas/MLflow evaluator, Promptfoo config, and limitations."""

import json
import sys
import uuid
from collections import Counter
from pathlib import Path

import httpx
import yaml
from sqlalchemy import delete

from app.db.models import EvalRun
from app.db.postgres import get_session_factory
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.promptfoo_provider import call_api  # noqa: E402
from evals.ragas_eval import (  # noqa: E402
    _extract_first_file_and_added_code,
    load_golden_dataset,
    run_evaluation,
)
from mcp_server.tools import verify_diff_line_numbers  # noqa: E402


def test_golden_dataset_has_15_valid_cases_across_categories() -> None:
    """Verify golden_dataset.jsonl has 15 cases (5 bug, 5 security, 5 docs_drift) & valid diffs."""
    cases = load_golden_dataset()
    assert len(cases) == 15

    counts = Counter(c.category for c in cases)
    assert counts == {"bug": 5, "security": 5, "docs_drift": 5}

    for case in cases:
        file_path, _ = _extract_first_file_and_added_code(case.diff_text)
        check = verify_diff_line_numbers(
            case.diff_text, file_path, case.expected_valid_lines[0]
        )
        assert check["valid"] is True, f"{case.case_id} invalid diff line: {check}"


async def test_ragas_eval_persists_to_postgres_and_mlflow() -> None:
    """Verify ragas_eval logs to MLflow, persists EvalRun to Postgres, and updates /analytics/ai."""
    report = await run_evaluation(mode="deterministic", model_tier="tier:lightweight")
    eval_uuid = uuid.UUID(report.eval_run_id)

    try:
        assert report.total_cases == 15
        assert 0.0 <= report.avg_faithfulness <= 1.0
        assert 0.0 <= report.avg_context_precision <= 1.0
        assert 0.0 <= report.avg_hallucination_rate <= 1.0
        assert report.mlflow_run_id

        factory = get_session_factory()
        async with factory() as session:
            row = await session.get(EvalRun, eval_uuid)
            assert row is not None
            assert row.mlflow_run_id == report.mlflow_run_id
            assert row.suite_name == "golden_dataset_v1"

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            ai_resp = await client.get("/api/v1/analytics/ai")
            assert ai_resp.status_code == 200
            assert ai_resp.json()["eval_summary"]["total_runs"] >= 1
    finally:
        factory = get_session_factory()
        async with factory() as session, session.begin():
            await session.execute(delete(EvalRun).where(EvalRun.id == eval_uuid))


def test_promptfoo_config_and_dynamic_tier_provider() -> None:
    """Verify promptfoo.yaml uses dynamic capability tiers and provider returns valid JSON."""
    cfg_path = REPO_ROOT / "evals" / "promptfoo.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    labels = {p["label"] for p in cfg["providers"]}
    assert labels == {"tier:lightweight", "tier:balanced"}
    tiers = {p["config"]["model_tier"] for p in cfg["providers"]}
    assert tiers == {"tier:lightweight", "tier:balanced"}

    res = call_api(
        "Review auth.py for ERR_AUTH_401",
        options={"config": {"model_tier": "tier:lightweight"}},
    )
    parsed = json.loads(res["output"])
    assert parsed["tier"] == "tier:lightweight"
    assert "ERR_AUTH_401" in res["output"]


def test_model_limitations_doc_exists() -> None:
    """Verify evals/MODEL_LIMITATIONS.md documents key failure modes and mitigations."""
    doc_path = REPO_ROOT / "evals" / "MODEL_LIMITATIONS.md"
    assert doc_path.exists()
    content = doc_path.read_text(encoding="utf-8")
    assert "verify_diff_line_numbers" in content
    assert "429" in content
    assert "Insufficient documentation" in content
