# MergeGuard AI — Antigravity Master Build Checklist

> **Instructions for Google Antigravity Agents:** Execute phases **strictly in order**. Use **Python 3.11** inside a dedicated **`.venv`** virtual environment for all backend/MCP/eval commands. Follow senior-engineer standards (`ruff`, `mypy`, `pytest`, Alembic migrations, structured JSON logging, non-root Dockerfiles). **NEVER hardcode vendor LLM model names**—always resolve via capability tiers (`tier:lightweight`, `tier:balanced`, `tier:free-fallback`).

---

## Phase 0: Senior-Engineer Repo Setup, Python 3.11 `.venv` & Guardrails

> **Phase 0 Status (2026-12-23):** Completed core Python 3.11 `.venv`, monorepo skeleton, `backend/pyproject.toml`, `.gitignore`, `.env.example`, `.pre-commit-config.yaml`, `.antigravity/rules.md`, `Makefile`, typed config/logging, and `test_phase0_foundation.py` (5/5 passing).

### 0.1 Python 3.11 Virtual Environment & Packaging
* [x] Verify `python3.11 --version` is installed locally; create isolated virtual environment:
  * `python3.11 -m venv .venv` (or `uv venv --python 3.11 .venv`) and activate it.
* [x] Initialize mono-repo layout (`backend/`, `mcp_server/`, `frontend/`, `gateway/`, `evals/`, `.antigravity/`, `.github/workflows/`).
* [x] Create `pyproject.toml` requiring `requires-python = ">=3.11,<3.12"` with pinned dependency groups (`[project.optional-dependencies]` for `dev`: `ruff`, `mypy`, `pytest`, `pytest-asyncio`, `httpx`, `pre-commit`).
* [x] Create `Makefile` with targets: `make setup`, `make lint`, `make typecheck`, `make test`, `make up`, `make down`, `make migrate`.
* [x] Add `.gitignore` excluding `.venv/`, `.env`, `__pycache__/`, `.mypy_cache/`, `.ruff_cache/`, `node_modules/`.

### 0.2 Pre-Commit, CI & Antigravity Guardrails
* [x] Create `.pre-commit-config.yaml` (`ruff`, `ruff-format`, `mypy`, trailing-whitespace, `detect-secrets`).
* [x] Create `.github/workflows/ci.yml` running `ruff check`, `mypy`, `pytest` (including the anti-hardcoding model test), and frontend `tsc --noEmit`.
* [x] Create `.antigravity/rules.md` enforcing:
  * Python 3.11 + `.venv` only.
  * Zero hardcoded LLM model strings in `backend/app/` or `frontend/src/`.
  * All GitHub/RAG/AST agent tools MUST live in `mcp_server/server.py`.
  * No PR comment posting without a verified `hitl_approval_token`.
* [x] Create `.antigravity/hooks.json` to run `ruff check` + `pytest` on backend edits and `promptfoo eval` on prompt edits.
* [x] Create `.env.example` with placeholders ONLY (`YOUR_GEMINI_API_KEY`, `YOUR_OPENAI_API_KEY`, `YOUR_ANTHROPIC_API_KEY`, `YOUR_OPENROUTER_API_KEY`, `YOUR_GITHUB_TOKEN`).
* [x] **Verification:** Run `make lint && make typecheck` inside `.venv` with zero errors.

---

## Phase 1: Dockerized Infrastructure & Dynamic Model Discovery Engine

> **Phase 1 Infrastructure Status (2026-12-23):** Completed `.gitattributes`, dynamic atomic config (`config.py`), `docker-compose.yml` (`postgres` + `pgvector`, `mongodb`, `redis`, optional `observability` Prometheus & MLflow profile, optional `local-llm` Ollama profile), non-root `backend/Dockerfile`, async DB/cache clients, Alembic `0001_enable_pgvector`, FastAPI `/health/{live,ready}` + `X-Request-ID` middleware, `test_no_hardcoding.py`, and `test_phase1_infrastructure.py`.

### 1.1 Core Services (`docker-compose.yml`)
* [x] Configure `postgres` (`pgvector/pgvector:pg16`, port `5432`) with Alembic migration `0001_enable_pgvector` enabling `CREATE EXTENSION IF NOT EXISTS vector;`.
* [x] Configure `mongo` (`mongo:7`, port `27017`), `redis` (`redis:7-alpine`, port `6379`), and optional `prometheus` under `profiles: ["observability"]`.
* [x] Configure `mlflow` (`ghcr.io/mlflow/mlflow:latest`, port `5000`, `profiles: ["observability"]`) and optional `ollama` service under `profiles: ["local-llm"]` bound to `127.0.0.1:11434`.
* [x] Add healthchecks to all containers and use `python:3.11-slim` with a non-root `appuser` for `backend/Dockerfile`.

### 1.2 Hybrid Dynamic Model Discovery (`backend/app/services/model_discovery.py`, `model_registry.py`, `llm_router.py`)
> **Phase 2 Status (2026-12-23):** Completed `ModelDiscoveryService`, `ModelRegistryService` (tier ranking, 5-token smoke-test gate, Redis cache & circuit-breaker cooldown), fault-tolerant `LLMRouter`, `/api/v1/models/{available,tiers,refresh}` endpoints, and `test_phase2_model_discovery.py` (`15/15` total tests passing).
* [x] Build async `ModelDiscoveryService` that probes active provider `/models` endpoints (Gemini, OpenAI, Anthropic, OpenRouter, Ollama) based solely on populated `.env` keys.
* [x] Fetch and cache LiteLLM's `model_prices_and_context_window.json` to enrich candidates with live pricing, context window, and `mode`.
* [x] Filter strictly for `chat` / `generateContent` + tool-calling support + context $\ge 32\text{k}$ (excluding audio/image/video/deprecated models).
* [x] Rank and assign `tier:lightweight`, `tier:balanced`, `tier:free-fallback`, and `tier:embedding`.
* [x] Implement 5-token ping **Smoke-Test Gate** before caching `VERIFIED` tiers in Redis (`models:registry:active`) and `LLMRouter` with automatic `429`/`5xx` failover & Redis cooldown.
* [x] Write `backend/tests/test_no_hardcoding.py` that fails CI if any raw vendor model ID, static DB/cache URL, or hardcoded `localhost` appears in `backend/app/`.
* [x] **Verification:** Run `docker compose up -d` and `pytest backend/tests/ -v` (`15/15` passing).

---

## Phase 2: Database Layer, Alembic Migrations & Structured Logging

> **Phase 2 Database & Observability Status (2026-12-23):** Completed `model_registry` readiness in `/health/ready`, SQLAlchemy 2.0 ORM models (`Review`, `DocChunk`, `EvalRun`, `HitlQueueItem`), Alembic `0002_core_tables.py` (with `tsvector` + GIN & HNSW cosine indexes), MongoDB typed collection accessors & `ensure_mongo_indexes()`, `RedisCache` with Prometheus `mergeguard_redis_cache_{hits,misses}_total` counters, and `test_db.py` (`20/20` total tests passing).

### 2.1 Core Config & Observability (`backend/app/core/`)
* [x] Implement `pydantic-settings` config (`config.py`) and `structlog` JSON logging with `X-Request-ID` correlation middleware.
* [x] Implement `/health/live` and `/health/ready` probes checking Postgres, MongoDB, Redis, and Model Registry readiness.

### 2.2 PostgreSQL + Alembic (`backend/alembic/`, `backend/app/db/postgres.py`)
* [x] Define SQLAlchemy 2.0 async models: `Review`, `DocChunk` (`Vector(768)`), `EvalRun`, `HitlQueueItem`.
* [x] Initialize Alembic (`alembic init -t async backend/alembic`) and generate initial migration (`0001_enable_pgvector` + `0002_core_tables`).

### 2.3 MongoDB & Redis (`backend/app/db/mongodb.py`, `redis.py`)
* [x] Configure async `Motor` client for `pr_diffs`, `raw_docs`, `prompt_templates`, `agent_traces`, `audit_logs` with `ensure_mongo_indexes()`.
* [x] Configure `redis.asyncio` helper (`RedisCache`) with TTL caching and cache hit/miss Prometheus counters.
* [x] **Verification:** Run `make migrate && pytest backend/tests/test_db.py` (`20/20` total suite passing).

---

## Phase 3: Dockerized RAG Pipeline & Citation Engine

> **Phase 3 Status (2026-12-23):** Completed Markdown-aware chunker (`chunker.py`), `EmbeddingService` with dimension normalization & deterministic local fallback (`embeddings.py`), idempotent dual-store MongoDB + Postgres ingestion (`ingest.py`), hybrid RRF (`pgvector` + `tsvector`) retriever (`retriever.py`), cited synthesis with deterministic grounding & Redis cache invalidation (`service.py`), `/api/v1/rag/{ingest,documents,query}` endpoints (`api/rag.py`), `scripts/seed_docs.py`, and `test_rag.py` (`26/26` total tests passing).

### 3.1 Ingestion & Chunking (`backend/app/rag/ingest.py`)
* [x] Implement Markdown-aware chunker preserving `file_name` and `## section_heading` metadata.
* [x] Resolve `tier:embedding` dynamically (with deterministic local fallback) and upsert into `doc_chunks` + `raw_docs`.

### 3.2 Hybrid Retrieval & Citations (`backend/app/rag/retriever.py`)
* [x] Implement hybrid scoring (PostgreSQL `tsvector` lexical + `pgvector` cosine similarity via RRF).
* [x] Format chunks with deterministic citations: `[filename §section, chunk_N]`.
* [x] Seed sample technical docs (`README.md`, `API_SPEC.md`, `SECURITY_POLICY.md`) via `scripts/seed_docs.py`.
* [x] **Verification:** Run `pytest backend/tests/test_rag.py` verifying top-K retrieval and citation formatting (`26/26` total suite passing).

---

## Phase 4: Custom MCP Server (`mcp_server/server.py`)

> **Phase 4 Status (2026-12-23):** Completed `mcp_server/tools.py` (5 production tools: `github_fetch_pr` with Redis cache + sample fallback, `rag_query_repo_docs`, `run_static_code_checks` AST/regex analyzer, `verify_diff_line_numbers`, and HITL-gated `github_post_approved_review` with MongoDB `audit_logs`), `mcp_server/server.py` (FastMCP tools + 3 read-only resources), non-root `mcp_server/Dockerfile` + `docker-compose.yml` `app` profile, expanded `test_no_hardcoding.py`, and `mcp_server/tests/test_mcp_tools.py` (`32/32` total tests passing).

### 4.1 FastMCP Tool Implementation
* [x] Implement `github_fetch_pr(repo_url, pr_number)` with Redis caching and offline sample-PR fallback.
* [x] Implement `rag_query_repo_docs(repo_id, query, top_k)`.
* [x] Implement `run_static_code_checks(file_path, code)` (AST/regex secret & anti-pattern scanner).
* [x] Implement `verify_diff_line_numbers(diff_text, cited_file, cited_line)` (anti-hallucination verifier).
* [x] Implement `github_post_approved_review(repo_url, pr_number, comments, approval_token)` enforcing HITL token verification.

### 4.2 MCP Resources & Containerization
* [x] Expose `mergeguard://prompts/{template_name}`, `mergeguard://models/active-tiers`, and `mergeguard://evals/latest-summary`.
* [x] **Verification:** Run `pytest mcp_server/tests/test_mcp_tools.py` confirming all 5 tools work and unapproved posts are rejected (`32/32` total suite passing).

---

## Phase 5: LangGraph Agentic Workflow & HITL Gate

> **Phase 5 Status (2026-12-24):** Completed `PromptTemplateSpec` & Jinja2 `StrictUndefined` registry (`registry.py`), 3 YAML templates (`code_review_v1.yaml`, `docs_drift_v1.yaml`, `rag_qa_v1.yaml`), idempotent `scripts/seed_prompts.py`, `ReviewState` (`state.py`), 7-node `StateGraph` with `AsyncPostgresSaver` durable `interrupt()` & `Command(resume=...)` (`review_graph.py`), and `test_graph.py` (`36/36` total tests passing).

### 5.1 Standardized Prompt Templates (`backend/app/prompts/`)
* [x] Create versioned YAML/Jinja2 templates: `code_review_v1.yaml`, `docs_drift_v1.yaml`, `rag_qa_v1.yaml`.
* [x] Seed templates into MongoDB `prompt_templates`.

### 5.2 LangGraph StateGraph (`backend/app/agents/review_graph.py`)
* [x] Define `ReviewState` TypedDict and wire nodes: `fetch_pr_and_docs` → `index_and_retrieve_rag` → `static_precheck` → `llm_code_and_docs_review` (resolving capability tiers dynamically) → `hallucination_and_eval_guard` → `hitl_approval_gate` (`interrupt()`) → `execute_approved_action`.
* [x] Attach `AsyncPostgresSaver` checkpointer for durable pause/resume across restarts.
* [x] **Verification:** Run `pytest backend/tests/test_graph.py` confirming `interrupt()` pause and `Command(resume=...)` execution (`36/36` total suite passing).

---

## Phase 6: FastAPI Endpoints, SSE Streaming & Metrics

> **Phase 6 Status (2026-12-24):** Completed `deps.py`, `reviews.py` (`POST /start`, `GET /`, `GET /{review_id}`, SSE `GET /{review_id}/stream`), `hitl.py` (`GET /queue`, `GET /{item_id}`, `POST /{item_id}/decision` with `409` guard, `GET /audit-export` JSON/CSV), `prompts.py` (`GET /`, `GET /{name}`, `POST /`, `POST /{name}/render`), `analytics.py` (`GET /bi`, `GET /ai`, `GET /infra`), Prometheus `/metrics` instrumentation in `main.py`, and `test_api.py` (`41/41` total tests passing).

* [x] Implement `models.py` (`GET /available`, `GET /tiers`, `POST /refresh`), `reviews.py` (`POST /start`, `GET /`, `GET /{id}`, `GET /{id}/stream`), `rag.py` (`POST /ingest`, `GET /documents`, `POST /query`), `hitl.py` (`GET /queue`, `GET /{id}`, `POST /{id}/decision`, `GET /audit-export`), `prompts.py` (`GET`, `POST`, `POST /{name}/render`), and `analytics.py` (`GET /bi`, `/ai`, `/infra`).
* [x] Mount `prometheus-fastapi-instrumentator` at `/metrics`.
* [x] **Verification:** Verify OpenAPI at `/openapi.json` & `/docs`, `/health/ready`, `/metrics`, and `pytest backend/tests/test_api.py` (`41/41` total suite passing).

---

## Phase 7: Automated Evaluation Suite (Promptfoo + Ragas + MLflow)

> **Phase 7 Status (2026-12-24):** Completed 15-case `evals/golden_dataset.jsonl`, `evals/ragas_eval.py` (logging to Postgres `eval_runs` + MLflow `sqlite:///evals/mlflow.db`, `avg_faithfulness: 0.8149`, `avg_hallucination_rate: 0.0`, `passed: true`), dynamic-tier `evals/promptfoo.yaml` + `evals/promptfoo_provider.py`, `evals/MODEL_LIMITATIONS.md`, expanded `test_no_hardcoding.py`, and `test_evals.py` (`45/45` total tests passing).

* [x] Create `evals/golden_dataset.jsonl` with 15 realistic PR bug, security, and doc-drift test cases.
* [x] Build `evals/ragas_eval.py` scoring faithfulness, context precision, and hallucination flag rate; log to Postgres `eval_runs` and MLflow.
* [x] Create `evals/promptfoo.yaml` resolving active `tier:lightweight` vs. `tier:balanced` dynamically via `evals/promptfoo_provider.py`.
* [x] Document observed model limitations in `evals/MODEL_LIMITATIONS.md`.
* [x] **Verification:** Run `python evals/ragas_eval.py --mode deterministic`, `test_promptfoo_config_and_dynamic_tier_provider`, and `pytest backend/tests/test_evals.py` (`45/45` total suite passing).

---

## Phase 8: TypeScript/React Frontend & 3-in-1 Dashboards

> **Phase 8 Status (2026-12-24):** Completed Vite + React 18 + TypeScript + Tailwind v4 + Recharts + Lucide frontend (`frontend/`), `DynamicModelSelector.tsx`, `ReviewWorkspace.tsx` (SSE streaming + cited RAG Q&A), `HitlQueue.tsx` (diff viewer + Approve/Reject + JSON/CSV audit export), `PromptLab.tsx`, `Dashboards.tsx` (Engineering BI | AI Evals | Infra & Cost Ops), expanded `test_no_hardcoding.py` over `frontend/src/`, `npm run typecheck && npm run build` passing, and `45/45` full backend/MCP pytest suite passing.

* [x] Scaffold Vite + React + TypeScript + Tailwind + Recharts + Lucide icons.
* [x] Build `DynamicModelSelector` consuming `GET /api/v1/models/available` (with a **Refresh Models** button and live cost/status badges).
* [x] Build `ReviewWorkspace.tsx`, `HitlQueue.tsx` (diff viewer + Approve/Reject + CSV/JSON audit export), `PromptLab.tsx`, and `Dashboards.tsx` (Engineering BI | AI Evals | Infra & Cost Ops).
* [x] **Verification:** Run `npm run typecheck && npm run build` (`0` errors) and full `pytest` suite (`45/45` passing).