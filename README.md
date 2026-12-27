# MergeGuard AI

**MergeGuard AI** is a production-grade, multi-model agentic PR code-review and documentation-drift guard built with **LangChain (`langchain-core`)**, **LangGraph** (with durable `AsyncPostgresSaver` HITL `interrupt()` and a self-correcting Reflexion patch loop), and **FastMCP**.
It pairs a **zero-hardcoding dynamic model router** (discovering live models and pricing across Gemini, OpenAI, Anthropic Claude, OpenRouter, and local Ollama) with **Dockerized Hybrid RAG** (`pgvector` + PostgreSQL `tsvector` RRF + MongoDB + Redis) to eliminate ungrounded findings.
Every review passes deterministic AST/regex security checks, diff-hunk line verification, **Ragas / Promptfoo / MLflow** evaluation gates, and **human-in-the-loop (HITL)** approval tokens before anything is posted to GitHub.

---

## System Architecture

```mermaid
flowchart LR
    UI["React + TypeScript UI\n(SSE Stream, HITL Inbox, Prompt Lab, 3-in-1 Dashboards)"] -->|"/api/v1/* + SSE"| API["FastAPI Backend\n(Prometheus /metrics, Async SQLAlchemy)"]
    API -->|"StateGraph + PostgresSaver interrupt()"| LG["LangGraph + LangChain Agent\n(Tool-Calling + Reflexion Patch Loop)"]
    LG -->|"@tool / StructuredTool"| MCP["FastMCP Server\n(5 Tools, 3 Read-Only Resources)"]
    LG -->|"Capability Tiers + 429/5xx Failover"| ROUTER["Dynamic Multi-Model Router\n(Gemini, OpenAI, Claude, OpenRouter, Ollama, Offline)"]
    MCP --> PG[("Postgres 16 + pgvector\n(HNSW + tsvector GIN + Checkpoints)")]
    MCP --> MONGO[("MongoDB 7\n(PR Diffs, Raw Docs, Prompts, Traces, Audit)")]
    MCP --> REDIS[("Redis 7\n(Model Registry, RAG & GitHub Cache, Cooldowns)")]
```

---

## Key Engineering Highlights

| Capability | Implementation |
| --- | --- |
| **Zero-Hardcoding Model Discovery** | Probes configured providers concurrently (`ModelDiscoveryService`), joins live pricing, runs a 5-token smoke-test gate, and routes via capability tiers (`tier:lightweight`, `tier:balanced`, `tier:free-fallback`, `tier:embedding`) with Redis cooldowns and `offline/deterministic-agent` fallback. |
| **Hybrid RRF Retrieval & Grounding** | Combines `pgvector` cosine similarity and PostgreSQL `tsvector` full-text search via Reciprocal Rank Fusion (RRF), enforcing `[filename §section, chunk_N]` citations and Redis cache versioning on re-ingest. |
| **Hallucination & Reflexion Guard** | `verify_diff_line_numbers` strips findings citing lines outside `@@ ... @@` diff hunks; `generate_fix_patch` + `validate_fix_patch` loop (up to 2 retries) until Python AST + static security checks pass. |
| **Durable HITL Governance** | LangGraph `AsyncPostgresSaver` persists graph state across restarts at `interrupt()`. `github_post_approved_review` enforces a single-use `approval_token` minted only upon human approval. |
| **Automated Evals & CI Fitness** | 15-case golden dataset (`evals/golden_dataset.jsonl`), Ragas-aligned faithfulness/precision/hallucination evaluator persisted to Postgres + MLflow, Promptfoo tier-matrix config, and static no-hardcoding CI tests (`test_no_hardcoding.py`). |

---

## Quickstart (2-Minute Local Launch)

### 1. Start Core Infrastructure (Postgres/pgvector, MongoDB, Redis)
```bash
cp .env.example .env
docker compose up -d --wait
```

### 2. Set Up Python 3.11 Backend, Migrations & Seed Data
```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\pip.exe install -e "./backend[dev]"
.venv\Scripts\alembic.exe -c backend/alembic.ini upgrade head
.venv\Scripts\python.exe scripts/seed_docs.py
.venv\Scripts\python.exe scripts/seed_prompts.py
```

### 3. Launch Backend API & React Frontend
```bash
# Terminal 1 — FastAPI (default port 8000):
.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload --port 8000

# Terminal 2 — Vite + React UI (default port 5173):
cd frontend
npm install
npm run dev
```

---

## Running Tests, Evals & Quality Gates

```bash
# Lint & strict type checks
.venv\Scripts\ruff.exe check backend/ mcp_server/ scripts/ evals/
.venv\Scripts\mypy.exe --config-file backend/pyproject.toml backend/app/ mcp_server/

# Full backend & FastMCP test suite (48 tests)
.venv\Scripts\pytest.exe backend/tests/ mcp_server/tests/ -v

# Deterministic Ragas/groundedness evaluation suite (persists to Postgres + MLflow)
.venv\Scripts\python.exe evals/ragas_eval.py --mode deterministic

# Frontend typecheck & production bundle
cd frontend && npm run typecheck && npm run build
```

---

## Cloud Deployment (Vercel + Render + Free Data Tiers)

- **Live Frontend (Vercel):** `https://<your-vercel-app>.vercel.app` (Root Directory: `frontend`, `VITE_API_BASE_URL=https://<your-render-backend>.onrender.com/api/v1`)
- **Live Backend API (Render Docker):** `https://<your-render-backend>.onrender.com` (Blueprint: [`render.yaml`](render.yaml), Dockerfile: [`backend/Dockerfile`](backend/Dockerfile), Health: `/health/live`)
- **Managed Data Plane (Free Tiers):**
  - **PostgreSQL + `pgvector`:** Neon (`DATABASE_URL` with `sslmode=require` normalized automatically for `asyncpg` and `psycopg`)
  - **MongoDB:** MongoDB Atlas M0 (`MONGODB_URL` with `mongodb+srv://...`)
  - **Redis:** Upstash Redis (`REDIS_URL` with `rediss://...` TLS)

