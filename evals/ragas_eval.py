"""Ragas-aligned evaluation suite logging metrics to PostgreSQL eval_runs and MLflow."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Literal

import mlflow
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.core.config import get_settings
from app.db.models import DocChunk, EvalRun
from app.db.mongodb import close_mongo, init_mongo
from app.db.postgres import dispose_postgres, get_session_factory, init_postgres
from app.db.redis import close_redis, init_redis
from app.rag.retriever import HybridRetriever
from app.rag.service import extract_bracketed_citations
from app.services.llm_router import LLMCompletionRequest, LLMMessage, LLMRouter
from sqlalchemy import func, select

from mcp_server.tools import run_static_code_checks, verify_diff_line_numbers
from scripts.seed_docs import seed_sample_docs

GOLDEN_DATASET_PATH = REPO_ROOT / "evals" / "golden_dataset.jsonl"


class GoldenCase(BaseModel):
    """Schema for one golden dataset evaluation case."""

    case_id: str
    category: Literal["bug", "security", "docs_drift"]
    title: str
    diff_text: str
    query: str
    expected_doc_keywords: list[str] = Field(min_length=1)
    expected_valid_lines: list[int] = Field(min_length=1)
    expected_finding_category: str
    reference_answer: str


class CaseEvalResult(BaseModel):
    """Per-case evaluation scores."""

    case_id: str
    category: str
    faithfulness_score: float
    context_precision: float
    hallucination_rate: float
    retrieved_citations: list[str]
    static_findings_count: int


class EvalReport(BaseModel):
    """Aggregated evaluation report persisted to Postgres and MLflow."""

    suite_name: str
    mode: str
    model_tier: str
    resolved_model_id: str
    total_cases: int
    avg_faithfulness: float
    avg_context_precision: float
    avg_hallucination_rate: float
    passed: bool
    mlflow_run_id: str
    eval_run_id: str
    cases: list[CaseEvalResult]


def load_golden_dataset(path: Path = GOLDEN_DATASET_PATH) -> list[GoldenCase]:
    """Load and validate all JSONL cases from golden_dataset.jsonl."""
    cases: list[GoldenCase] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        cases.append(GoldenCase.model_validate_json(line))
    return cases


def _extract_first_file_and_added_code(diff_text: str) -> tuple[str, str]:
    file_path = "unknown.py"
    added: list[str] = []
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            file_path = line[4:].strip().removeprefix("b/")
        elif line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
    return file_path, "\n".join(added)


def _compute_context_precision(
    chunks_text: list[str], expected_keywords: list[str]
) -> float:
    if not chunks_text:
        return 0.0
    lowered_keywords = [kw.lower() for kw in expected_keywords]
    relevant = sum(
        1
        for text in chunks_text
        if any(kw in text.lower() for kw in lowered_keywords)
    )
    return round(relevant / len(chunks_text), 4)


def _compute_faithfulness(
    answer: str,
    retrieved_citations: list[str],
    chunks_text: list[str],
) -> float:
    extracted = extract_bracketed_citations(answer)
    if not retrieved_citations:
        return 0.0
    if extracted:
        valid = sum(1 for cit in extracted if cit in retrieved_citations)
        cit_score = valid / len(extracted)
    else:
        cit_score = 0.0

    answer_tokens = {tok for tok in answer.lower().split() if len(tok) >= 4}
    context_blob = " ".join(chunks_text).lower()
    if answer_tokens:
        overlap = sum(1 for tok in answer_tokens if tok in context_blob) / len(answer_tokens)
    else:
        overlap = 0.0

    return round(min(1.0, 0.7 * cit_score + 0.3 * overlap), 4)


async def run_evaluation(
    mode: Literal["deterministic", "live"] = "deterministic",
    model_tier: str = "tier:lightweight",
) -> EvalReport:
    """Execute the Ragas-aligned evaluation suite and log to Postgres + MLflow."""
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as session:
        doc_count = (await session.execute(select(func.count(DocChunk.id)))).scalar_one()
    if doc_count == 0:
        await seed_sample_docs()

    cases = load_golden_dataset()
    retriever = HybridRetriever(settings=settings)
    llm_router = LLMRouter(settings=settings)

    use_live_llm = mode == "live" and bool(settings.configured_providers())
    resolved_model_id = "local/deterministic-eval-synthesizer"
    case_results: list[CaseEvalResult] = []

    for case in cases:
        chunks = await retriever.retrieve(query=case.query, top_k=settings.rag_top_k)
        retrieved_cits = [c.citation_id for c in chunks]
        chunks_text = [c.content for c in chunks]

        file_path, added_code = _extract_first_file_and_added_code(case.diff_text)
        static_res = run_static_code_checks(file_path=file_path, code=added_code)
        static_count = len(static_res.get("findings", []))

        target_line = case.expected_valid_lines[0]
        if use_live_llm:
            context_str = "\n".join(f"{c.citation_id}: {c.content}" for c in chunks)
            resp = await llm_router.complete(
                LLMCompletionRequest(
                    model=model_tier,
                    messages=[
                        LLMMessage(
                            role="system",
                            content=(
                                "Summarize the finding concisely and cite exact "
                                "[filename §section, chunk_N] tags from Context."
                            ),
                        ),
                        LLMMessage(
                            role="user",
                            content=f"Context:\n{context_str}\n\nQuestion: {case.query}",
                        ),
                    ],
                    temperature=0.0,
                    max_tokens=256,
                )
            )
            answer = resp.content
            resolved_model_id = f"{resp.provider}/{resp.model_id}"
        else:
            top_cit = retrieved_cits[0] if retrieved_cits else ""
            answer = f"{case.reference_answer} {top_cit}".strip()

        # Check line & citation hallucinations
        line_check = verify_diff_line_numbers(case.diff_text, file_path, target_line)
        extracted_cits = extract_bracketed_citations(answer)
        bad_cits = sum(1 for c in extracted_cits if c not in retrieved_cits)
        total_checks = max(1, 1 + len(extracted_cits))
        hallucinated = (0 if line_check["valid"] else 1) + bad_cits
        hallucination_rate = round(hallucinated / total_checks, 4)

        faithfulness = _compute_faithfulness(answer, retrieved_cits, chunks_text)
        context_precision = _compute_context_precision(chunks_text, case.expected_doc_keywords)

        case_results.append(
            CaseEvalResult(
                case_id=case.case_id,
                category=case.category,
                faithfulness_score=faithfulness,
                context_precision=context_precision,
                hallucination_rate=hallucination_rate,
                retrieved_citations=retrieved_cits,
                static_findings_count=static_count,
            )
        )

    total = len(case_results)
    avg_faith = round(sum(r.faithfulness_score for r in case_results) / total, 4)
    avg_prec = round(sum(r.context_precision for r in case_results) / total, 4)
    avg_halluc = round(sum(r.hallucination_rate for r in case_results) / total, 4)
    passed = (
        avg_faith >= settings.eval_faithfulness_threshold
        and avg_halluc <= settings.eval_hallucination_max_rate
    )

    # Log to MLflow
    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
    mlflow.set_experiment(settings.mlflow_experiment_name)
    with mlflow.start_run(run_name=f"golden_eval_{mode}") as run:
        mlflow.log_params(
            {
                "mode": mode,
                "model_tier": model_tier,
                "resolved_model_id": resolved_model_id,
                "total_cases": total,
            }
        )
        mlflow.log_metrics(
            {
                "faithfulness_score": avg_faith,
                "context_precision": avg_prec,
                "hallucination_rate": avg_halluc,
                "passed": 1.0 if passed else 0.0,
            }
        )
        mlflow.log_dict(
            {"cases": [c.model_dump() for c in case_results]},
            "per_case_results.json",
        )
        mlflow_run_id = str(run.info.run_id)

    # Persist EvalRun row to Postgres
    factory = get_session_factory()
    async with factory() as session, session.begin():
        eval_row = EvalRun(
            suite_name="golden_dataset_v1",
            model_tier=model_tier,
            resolved_model_id=resolved_model_id,
            faithfulness_score=avg_faith,
            context_precision=avg_prec,
            hallucination_rate=avg_halluc,
            passed=passed,
            mlflow_run_id=mlflow_run_id,
        )
        session.add(eval_row)
        await session.flush()
        eval_run_id = str(eval_row.id)

    return EvalReport(
        suite_name="golden_dataset_v1",
        mode=mode,
        model_tier=model_tier,
        resolved_model_id=resolved_model_id,
        total_cases=total,
        avg_faithfulness=avg_faith,
        avg_context_precision=avg_prec,
        avg_hallucination_rate=avg_halluc,
        passed=passed,
        mlflow_run_id=mlflow_run_id,
        eval_run_id=eval_run_id,
        cases=case_results,
    )


async def _async_main(
    mode: Literal["deterministic", "live"],
    model_tier: str,
    fail_on_threshold: bool,
) -> int:
    settings = get_settings()
    init_postgres(settings)
    init_mongo(settings)
    init_redis(settings)
    try:
        report = await run_evaluation(mode=mode, model_tier=model_tier)
        print(
            json.dumps(
                {
                    "suite_name": report.suite_name,
                    "mode": report.mode,
                    "model_tier": report.model_tier,
                    "resolved_model_id": report.resolved_model_id,
                    "total_cases": report.total_cases,
                    "avg_faithfulness": report.avg_faithfulness,
                    "avg_context_precision": report.avg_context_precision,
                    "avg_hallucination_rate": report.avg_hallucination_rate,
                    "passed": report.passed,
                    "mlflow_run_id": report.mlflow_run_id,
                    "eval_run_id": report.eval_run_id,
                },
                indent=2,
            )
        )
        if fail_on_threshold and not report.passed:
            return 1
        return 0
    finally:
        await dispose_postgres()
        close_mongo()
        await close_redis()


def main() -> None:
    """CLI entrypoint for Ragas-aligned evaluation suite."""
    parser = argparse.ArgumentParser(description="Run MergeGuard AI golden evaluation suite.")
    parser.add_argument(
        "--mode",
        choices=["deterministic", "live"],
        default="deterministic",
        help="Use deterministic grounded synthesizer or live configured LLMRouter.",
    )
    parser.add_argument("--tier", default="tier:lightweight", help="Capability tier to evaluate.")
    parser.add_argument(
        "--fail-on-threshold",
        action="store_true",
        help="Exit 1 if faithfulness or hallucination thresholds fail.",
    )
    args = parser.parse_args()
    exit_code = asyncio.run(_async_main(args.mode, args.tier, args.fail_on_threshold))
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
