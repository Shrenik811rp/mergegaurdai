# MergeGuard AI

MergeGuard AI reviews GitHub pull requests for bugs, security issues, and documentation drift, proposes self-checked code patches, and pauses for human sign-off before anything is posted back to GitHub.

Most LLM code reviewers fail in predictable ways: they comment on line numbers that do not exist in the diff, cite outdated or invented internal rules, break whenever a vendor deprecates a model ID, or post noisy comments automatically. MergeGuard is built around deterministic guardrails so probabilistic model output is verified before a developer ever sees it.

> **Live Demo:** `https://myprojectmergegaurdai.vercel.app` · **API Docs:** `https://mergeguard-ai-backend.onrender.com/docs` · **Health Check:** `https://mergeguard-ai-backend.onrender.com/health/ready`
>
> *No API keys required to try it locally—the app includes a deterministic offline mode that exercises the full pipeline, RAG retrieval, patch loop, and approval queue end to end.*

---

## Why It Works This Way

| Failure Mode in Naive PR Bots | How MergeGuard Handles It |
| --- | --- |
| **Hallucinated line numbers** on multi-hunk diffs | `verify_diff_line_numbers` parses unified diff hunks (`@@ -a,b +c,d @@`) and drops any finding pointing outside changed lines. |
| **Ungrounded policy claims** | Hybrid RAG (`pgvector` + PostgreSQL `tsvector` with Reciprocal Rank Fusion) retrieves repo docs and validates every `[filename §section, chunk_N]` citation against the retrieved set. |
| **Broken model IDs & `429` rate limits** | Zero hardcoded model names anywhere in application code (enforced in CI by `test_no_hardcoding.py`). Models are discovered at runtime, smoke-tested with a 5-token probe, routed by capability tier, and placed in Redis cooldown on failure. |
| **Unverified auto-generated fixes** | A LangGraph Reflexion loop (`generate_fix_patch` -> `validate_fix_patch`) checks generated patches with Python `ast` and static security rules, retrying up to 2 times with error feedback before human review. |
| **Lost state or unauthorized GitHub writes** | `AsyncPostgresSaver` checkpoints graph state in PostgreSQL at LangGraph `interrupt()`. Resuming hours later (even after a backend restart) mints a single-use `approval_token` checked server-side inside the MCP tool before posting. |

---

## Architecture

```mermaid
flowchart LR
    UI["React + TypeScript UI\n(SSE Stream, HITL Queue, Prompt Lab, Dashboards)"]
    API["FastAPI Backend\n(/api/v1/*, SSE, /metrics, Async SQLAlchemy)"]
    LG["LangGraph + LangChain Agent\n(StateGraph, Tool-Calling, Reflexion Loop, interrupt())"]
    ROUTER["Dynamic Multi-Model Router\n(Gemini, OpenAI, Claude, OpenRouter, Ollama, Offline)"]
    MCP["FastMCP Server\n(5 Tools, 3 Read-Only Resources)"]
    PG[("PostgreSQL 16 + pgvector\n(Reviews, HNSW + tsvector GIN, HITL, Evals, Checkpoints)")]
    MONGO[("MongoDB 7\n(Raw Diffs, Raw Docs, Prompts, Traces, Audit Logs)")]
    REDIS[("Redis 7\n(Model Registry, Cooldowns, RAG & PR Cache)")]

    UI -->|REST + SSE| API
    API --> LG
    LG -->|Capability Tiers + 429/5xx Failover| ROUTER
    LG -->|LangChain @tool wrappers| MCP
    MCP --> PG
    MCP --> MONGO
    MCP --> REDIS
    ROUTER --> REDIS
```

### Request Lifecycle (What Happens When You Run a Review)

1. **`fetch_pr_and_docs`** — Pulls PR metadata and unified diff via `github_fetch_pr` (cached in Redis, with a built-in `sample://` fallback for offline demos), stores the raw diff in MongoDB `pr_diffs`, and creates a `reviews` row in Postgres.
2. **`index_and_retrieve_rag`** — Queries ingested repo documentation using hybrid RRF retrieval (`0.6` vector cosine + `0.4` lexical `ts_rank_cd`) to pull relevant specs and security policies.
3. **`static_precheck`** — Runs deterministic Python AST and regex checks on changed files (hardcoded secrets, `eval`/`exec`, bare `except`, SQL string interpolation, and hardcoded LLM model IDs).
4. **`llm_code_and_docs_review`** — Renders versioned YAML/Jinja2 prompt templates (`code_review_v1`, `docs_drift_v1`) from MongoDB using `StrictUndefined` and executes up to 3 bounded LangChain tool-calling rounds via `LLMRouter.complete_with_tools()`.
5. **`hallucination_and_eval_guard`** — Verifies every finding's file path and line number against the actual diff hunks and cross-checks all doc citations against retrieved chunks. Fabricated findings are stripped and logged as `hallucination_flags`.
6. **`generate_fix_patch` -> `validate_fix_patch`** — Synthesizes a unified fix patch and runs syntax + static security checks on it. If validation fails, a conditional edge loops back with the validation errors (up to 2 retries).
7. **`hitl_approval_gate`** — Persists a `pending` row in `hitl_queue_items` and pauses execution via LangGraph `interrupt()`, checkpointing the full `ReviewState` to Postgres.
8. **`execute_approved_action`** — When a reviewer clicks **Approve & Post** (or **Reject**) in the UI, FastAPI resumes the paused `thread_id` with `Command(resume=...)`. On approval, `github_post_approved_review` verifies the single-use `approval_token` in Postgres, posts (or dry-runs without a write token), and appends an immutable record to MongoDB `audit_logs` and `agent_traces`.

---

## Design Decisions & Trade-offs

- **Explicit `StateGraph` over an autonomous ReAct loop:** Unbounded agent loops burn unpredictable tokens and can skip safety checks. A fixed graph guarantees every PR runs static checks, diff-line verification, and the HITL gate in order, while still allowing bounded tool-calling (max 3 rounds) inside the review node when the model needs extra doc context.
- **PostgreSQL (`pgvector` + `tsvector`) instead of a separate vector DB:** Running Postgres for relational state (`reviews`, `hitl_queue_items`, `eval_runs`, LangGraph checkpoints) alongside HNSW vector search and GIN full-text search removes an extra stateful service to operate and lets hybrid RRF retrieval run inside one database. MongoDB handles variable-schema artifacts (raw PR diffs, full docs, versioned prompts, nested agent traces, audit logs).
- **Embedding dimension normalization (`EMBEDDING_DIMENSION=768`):** Swapping between Gemini, OpenAI, Ollama, or local hash embeddings normally breaks `pgvector` column dimensions. `EmbeddingService` projects/pads and L2-normalizes every vector to the configured target dimension so providers can rotate without schema migrations.
- **Capability tiers instead of model names:** Callers request `tier:lightweight`, `tier:balanced`, `tier:free-fallback`, or `tier:embedding`. `ModelDiscoveryService` polls only active provider `/models` endpoints in parallel, joins live pricing metadata, filters out non-chat/non-tool modalities, smoke-tests candidates, and caches the verified chain in Redis.
- **Isolated FastMCP tool boundary:** GitHub access, RAG search, AST scanning, diff-hunk validation, and approval-gated writes live behind FastMCP (`mcp_server/server.py`) rather than inside prompt orchestration code. Any MCP client can call the same tools under the same `approval_token` enforcement.

---

## Web Application Screens

The React + TypeScript frontend (`frontend/`) exposes four views plus a top-bar `DynamicModelSelector` (displaying live resolved models per tier, cost per 1M tokens, health/cooldown status, and manual refresh):

1. **Review Workspace** — Paste any public GitHub PR URL + number (or click **Load Sample PR #42**), watch the 8-stage SSE pipeline stream live, inspect the LangChain/MCP tool-call trace and verified fix patch, approve/reject directly, or upload new `.md`/`.txt` docs into the Cited Technical Docs Q&A panel.
2. **HITL Queue** — Filter pending/approved/rejected reviews, inspect color-coded unified diffs alongside verified findings and hallucination-guard counts, add reviewer notes, and export immutable audit logs as JSON or CSV.
3. **Prompt Lab** — Inspect, edit, and save versioned Jinja2 prompt templates to MongoDB (rejecting raw vendor model IDs with HTTP `422`), and test-render variables with strict missing-variable validation.
4. **Dashboards (3-in-1)** — Live aggregations backed by Postgres, MongoDB, and Prometheus counters (no hardcoded dummy data):
   - *Engineering BI*: review volume, status split, findings caught, HITL approval rate, turnaround latency.
   - *AI Evals*: Ragas faithfulness, context precision, hallucination rate, and per-model latency/cost comparisons.
   - *Infra & Cost Ops*: Redis cache hit ratio, P50/P95 latency, estimated LLM spend, active tier mappings, and dependency health.

---

## API & MCP Surface

| Layer | Endpoints / Identifiers |
| --- | --- |
| **Reviews & Streaming** | `POST /api/v1/reviews/start`, `GET /api/v1/reviews/{id}/stream` (SSE) |
| **HITL & Audit** | `GET /api/v1/hitl/queue`, `GET /api/v1/hitl/{item_id}`, `POST /api/v1/hitl/{item_id}/decision`, `GET /api/v1/hitl/audit-export?format=json\|csv` |
| **Hybrid RAG** | `POST /api/v1/rag/ingest`, `GET /api/v1/rag/documents`, `POST /api/v1/rag/query` |
| **Dynamic Models** | `GET /api/v1/models/available`, `GET /api/v1/models/tiers`, `POST /api/v1/models/refresh` |
| **Prompts & Analytics** | `GET/POST /api/v1/prompts`, `POST /api/v1/prompts/{name}/render`, `GET /api/v1/analytics/{bi\|ai\|infra}` |
| **Ops & Probes** | `GET /health/live`, `GET /health/ready`, `GET /metrics` (Prometheus) |
| **FastMCP Tools (5)** | `github_fetch_pr`, `rag_query_repo_docs`, `run_static_code_checks`, `verify_diff_line_numbers`, `github_post_approved_review` |
| **FastMCP Resources (3)** | `mergeguard://prompts/{template_name}`, `mergeguard://models/active-tiers`, `mergeguard://evals/latest-summary` |

---

## Quickstart (Local Development)

### Prerequisites

- Docker Desktop (or Docker Engine with Compose)
- Python 3.11 (`>=3.11,<3.12`)
- Node.js 20+

### 1. Clone and start backing services (Postgres/pgvector, MongoDB, Redis)

```bash
git clone https://github.com/Shrenik811rp/mergegaurdai.git
cd mergegaurdai
cp .env.example .env
docker compose up -d --wait
```

### 2. Install backend, run migrations, and seed sample docs & prompts

**macOS / Linux:**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e "./backend[dev]"
alembic -c backend/alembic.ini upgrade head
python scripts/seed_docs.py
python scripts/seed_prompts.py
```

**Windows (PowerShell):**
```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e "./backend[dev]"
alembic -c backend/alembic.ini upgrade head
python scripts/seed_docs.py
python scripts/seed_prompts.py
```

### 3. Run the API and frontend

**Terminal 1 — FastAPI (port 8000):**
```bash
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

**Terminal 2 — React + Vite (port 5173):**
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Swagger UI is available at `http://localhost:8000/docs` and Prometheus metrics at `http://localhost:8000/metrics`.

### 60-Second Walkthrough (Works Offline)

1. In **Review Workspace**, click **Load Sample PR (#42)** and **Run Review**. All 8 stages stream via SSE and pause at **HITL Approval Gate**.
2. Expand the **Tool-Call Trace** and inspect the AST-verified fix patch.
3. Click **Approve & Post Review** (or open **HITL Queue** to inspect the full diff and export the audit log as JSON/CSV).
4. In **Cited Technical Docs Q&A**, ask *"What triggers ERR_AUTH_401?"* or upload a local `.md` file via **+ Ingest Technical Doc** to test hybrid RRF search and `[filename §section, chunk_N]` citations.
5. Open **Dashboards** to inspect live BI, AI eval, and Redis cache metrics.

### Enabling Live LLM Providers (Optional)

Add any combination of keys to `.env`, restart `uvicorn`, and click **Refresh** in the top-right model selector:

- `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` (unconfigured providers are skipped automatically)
- `OLLAMA_API_BASE_URL` for locally pulled models
- `GITHUB_TOKEN` (optional; raises GitHub REST API rate limits for public PRs, and enables real PR comment posting if granted write scope—otherwise approved posts execute safely in `dry_run_posted` mode)

---

## Testing, Evaluations & Known Limitations

With the virtual environment activated and Docker services running:

```bash
# Lint and strict type checking (42 backend + MCP source files)
ruff check backend/ mcp_server/ scripts/ evals/
mypy --config-file backend/pyproject.toml backend/app/ mcp_server/

# Full backend, MCP, and zero-hardcoding test suite (48 tests against live Postgres/Mongo/Redis)
pytest backend/tests/ mcp_server/tests/ -v

# Ragas-aligned groundedness evaluation (15-case golden dataset -> Postgres eval_runs + MLflow)
python evals/ragas_eval.py --mode deterministic

# Promptfoo capability-tier matrix (tier:lightweight vs tier:balanced)
npx --yes promptfoo@latest eval -c evals/promptfoo.yaml --no-cache

# Frontend typecheck and production bundle
cd frontend && npm run typecheck && npm run build
```

### Evaluation Coverage & Honest Trade-offs

- **Golden Dataset (`evals/golden_dataset.jsonl`):** 15 structured cases split evenly across bug detection (5), security/HITL policy (5), and documentation drift (5).
- **Static CI Guard (`backend/tests/test_no_hardcoding.py`):** Fails tests if raw vendor model IDs, static DB URLs, or hardcoded `localhost` strings appear inside `backend/app/`, `mcp_server/`, or `evals/`.
- **Documented Failure Modes (`evals/MODEL_LIMITATIONS.md`):** Covers diff line-number drift on multi-hunk patches, citation fabrication under sparse context, lightweight-model JSON schema drift, free-tier `429` bursts, and cross-file context limits in single-hunk diffs—along with the exact code-level mitigation for each.
- **Current Scope Boundaries:** MergeGuard proposes and validates unified fix patches and posts human-approved review feedback; it intentionally does not auto-commit to git branches or auto-resolve git merge conflicts.

---

## Project Layout

```text
.
├── backend/
│   ├── alembic/                  # 0001_enable_pgvector, 0002_core_tables
│   ├── app/
│   │   ├── agents/               # LangGraph StateGraph, ReviewState, LangChain @tool wrappers
│   │   ├── api/                  # reviews (SSE), hitl, rag, models, prompts, analytics, health
│   │   ├── core/                 # pydantic-settings config, structlog setup
│   │   ├── db/                   # Async SQLAlchemy ORM, MongoDB collections, RedisCache + Prometheus
│   │   ├── prompts/              # Jinja2 StrictUndefined registry + versioned YAML templates
│   │   ├── rag/                  # Markdown chunker, dimension-normalized embeddings, RRF retriever
│   │   └── services/             # ModelDiscoveryService, ModelRegistryService, LLMRouter
│   ├── tests/                    # Infrastructure, DB, discovery, RAG, graph, API, evals, no-hardcoding
│   └── Dockerfile                # Multi-stage non-root python:3.11-slim build (appuser)
├── mcp_server/
│   ├── server.py                 # FastMCP server (5 tools, 3 read-only resources)
│   ├── tools.py                  # GitHub PR fetch, RAG bridge, AST scanner, diff verifier, HITL poster
│   ├── tests/                    # MCP tool & HITL token enforcement tests
│   └── Dockerfile                # Non-root MCP container
├── evals/
│   ├── golden_dataset.jsonl      # 15 bug / security / docs-drift evaluation cases
│   ├── ragas_eval.py             # Faithfulness, context precision, hallucination evaluator -> Postgres + MLflow
│   ├── promptfoo.yaml            # Dynamic tier:lightweight vs tier:balanced eval config
│   └── MODEL_LIMITATIONS.md      # Known LLM failure modes and engineering mitigations
├── frontend/                     # React + TypeScript + Vite + Tailwind + Recharts (Vercel-ready)
├── scripts/                      # Idempotent seed_docs.py and seed_prompts.py
├── docker-compose.yml            # Postgres 16 (pgvector), MongoDB 7, Redis 7, optional app/observability profiles
└── render.yaml                   # Render Docker deployment blueprint
```

---

## Cloud Deployment

The project splits cleanly across free managed tiers without exposing backend secrets to the browser:

- **Frontend (Vercel):** Set Root Directory to `frontend` and configure `VITE_API_BASE_URL=https://<render-service>.onrender.com/api/v1` (no API keys or DB URIs in Vercel).
- **Backend (Render Docker):** Uses [`render.yaml`](render.yaml) and [`backend/Dockerfile`](backend/Dockerfile) with `/health/live` health checks.
- **Data Plane:** Neon PostgreSQL (`DATABASE_URL` with `sslmode=require`, normalized automatically for `asyncpg` and `psycopg`), MongoDB Atlas M0 (`MONGODB_URL`), and Upstash Redis (`REDIS_URL` over `rediss://` TLS).
