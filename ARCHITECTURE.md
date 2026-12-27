# MergeGuard AI — Complete System Architecture

> **Purpose:** Production-grade, $0/month open-source **Multi-Model GenAI, Agentic, Custom MCP & RAG Pull Request Review Platform** built with **Python 3.11 (`.venv`) + FastAPI**, TypeScript/React, LangGraph, Dockerized SQL/NoSQL + Vector Storage, **Dynamic Model Discovery (Zero Hardcoded Models)**, Automated Evals, and Human-in-the-Loop (HITL) Verification.

---

## 1. Executive Summary & Resume Alignment

**MergeGuard AI** solves two real-world engineering bottlenecks created by rapid AI-assisted coding:
1. **Subtle bugs & security flaws** slipping into GitHub Pull Requests.
2. **Technical documentation (`README.md`, API specs, runbooks) drifting out of sync** whenever code changes.

| Resume Deliverable | Implementation in MergeGuard AI |
| :--- | :--- |
| **Full-Stack Python (FastAPI) + TypeScript/React** | Async **Python 3.11** FastAPI REST/SSE backend + Vite/React/TypeScript interactive UI & Recharts dashboards. |
| **Multi-Model LLM Integration (OpenAI, Claude, Gemini)** | **Hybrid Dynamic Model Discovery Engine** + **LiteLLM Proxy** routing by capability tier (`tier:lightweight`, `tier:balanced`, `tier:free-fallback`)—zero hardcoded model strings. |
| **Dockerized RAG + SQL/NoSQL Storage** | **PostgreSQL 16 + `pgvector`** (Alembic-migrated BI tables, evals, vector embeddings), **MongoDB** (raw PR diffs, prompt templates, agent logs), **Redis** (semantic/response cache & model registry cache). |
| **LangChain & LangGraph + REST API Tool-Calling** | Stateful multi-step LangGraph workflow calling a **Custom MCP Server** wrapping GitHub REST API, static/AST validators, and internal RAG endpoints. |
| **Standardized Prompt Templates (Code-Review & Docs POCs)** | Versioned YAML/Jinja2 prompt templates (`security_review`, `bug_hunter`, `docs_drift`) editable and testable from the UI. |
| **Automated Evals & Hallucination Checks** | **Promptfoo** (CI/CD prompt regression & model comparison) + **Ragas** (faithfulness, context precision, hallucination detection) + **MLflow** tracing. |
| **Human-in-the-Loop (HITL) Verification** | LangGraph `interrupt()` checkpoint pausing every PR review or prompt update in an Approval Queue before comments are posted or templates are deployed. |

---

## 2. High-Level Architecture Diagram

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                     FRONTEND (TypeScript + React + Vite)                     │
│  [PR Review Workspace]  [HITL Approval Queue]  [Prompt Lab]  [3 Dashboards]  │
└──────────────────────────────────────┬───────────────────────────────────────┘
                                       │ HTTPS / REST / SSE Streaming
┌──────────────────────────────────────▼───────────────────────────────────────┐
│                 BACKEND API (Python 3.11 + FastAPI + structlog)              │
│  /api/v1/reviews  /api/v1/rag  /api/v1/hitl  /api/v1/models  /health/{live,  │
│  ready}  /metrics                                                            │
└──────────┬───────────────────────────┬──────────────────────────┬────────────┘
           │                           │                          │
           ▼                           ▼                          ▼
┌─────────────────────────┐ ┌──────────────────────┐ ┌─────────────────────────┐
│  LANGGRAPH ORCHESTRATOR │ │  CUSTOM MCP SERVER   │ │ DYNAMIC MODEL DISCOVERY │
│  - PR Fetcher Node      │◄► (FastMCP / Stdio-SSE)│ │ + LITELLM AI GATEWAY    │
│  - RAG Retriever Node   │ │  Tools:              │ │  Tiers (No Hardcoding): │
│  - Code Review Node     │ │   • github_get_pr    │ │   • tier:lightweight    │
│  - Docs-Drift Node      │ │   • github_post_cmt  │ │   • tier:balanced       │
│  - Hallucination Guard  │ │   • rag_search_docs  │ │   • tier:free-fallback  │
│  - HITL interrupt()     │ │   • lint_ast_check   │ │   • tier:embedding      │
└──────────┬──────────────┘ └──────────┬───────────┘ └────────────┬────────────┘
           │                           │                          │
           ▼                           ▼                          ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                 DOCKERIZED DATA, CACHE & OBSERVABILITY LAYER                 │
│  ┌────────────────────┐  ┌────────────────────┐  ┌────────────────────────┐  │
│  │ PostgreSQL 16 +    │  │ MongoDB Community  │  │ Redis 7                │  │
│  │ pgvector (Alembic) │  │ - Raw PR Diffs     │  │ - Semantic/RAG Cache   │  │
│  │ - PR & BI Metrics  │  │ - Prompt Templates │  │ - Verified Model Tiers │  │
│  │ - Doc Embeddings   │  │ - Agent Audit Logs │  │ - Rate-Limit Guard     │  │
│  │ - LangGraph State  │  └────────────────────┘  └────────────────────────┘  │
│  └────────────────────┘                          ┌────────────────────────┐  │
│                                                  │ MLflow + Promptfoo +   │  │
│                                                  │ Ragas Eval Engine      │  │
│                                                  └────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Technology Stack & Senior Engineering Standards ($0 / Open-Source)

| Layer | Technology | License / Cost | Role |
| :--- | :--- | :--- | :--- |
| **Runtime & Env** | **Python 3.11** + `.venv` (`uv` / `pip-tools`) + `pyproject.toml` | PSF / $0 | Reproducible isolated virtual environment; `python:3.11-slim` non-root Docker images |
| **Code Quality & CI** | `ruff` (lint + format), `mypy` (strict), `pre-commit`, `pytest`, GitHub Actions | MIT / $0 | Enforces type safety, formatting, anti-hardcoding lint rules, and automated test gates |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, Recharts | MIT / $0 | Interactive PR diff viewer, dynamic model selector, HITL inbox, 3-in-1 dashboards |
| **Backend API** | FastAPI, Pydantic v2, Uvicorn, `structlog`, `prometheus-fastapi-instrumentator` | MIT / $0 | Async API, SSE streaming, structured JSON logging with `X-Request-ID`, `/health/live` & `/health/ready` |
| **Agent Orchestration** | LangChain, LangGraph, `langgraph-checkpoint-postgres` | MIT / $0 | Multi-step graph, state persistence, and `interrupt()` HITL gates |
| **Custom MCP Server** | Python **FastMCP** (`mcp` SDK) | MIT / $0 | Standardized Model Context Protocol server exposing GitHub, RAG, and AST/Lint tools |
| **Model Discovery & Gateway** | **Hybrid `ModelDiscoveryService`** + **LiteLLM Proxy** | MIT / $0 | Polls live provider `/models` APIs + LiteLLM cost registry; routes strictly by capability tier |
| **SQL + Vector DB** | **PostgreSQL 16 + `pgvector`** + **Alembic** | PostgreSQL / $0 | Versioned schema migrations, relational BI tables, LangGraph checkpoints, vector search |
| **NoSQL DB** | **MongoDB 7 Community** (`Motor`) | SSPL / $0 | Schema-flexible storage for raw Git diffs, versioned prompt templates, and JSON traces |
| **Cache** | **Redis 7 Alpine** | BSD / $0 | Caches RAG queries, GitHub API responses, and verified dynamic model tier mappings |
| **Evals & Observability** | **MLflow** + **Ragas** + **Promptfoo** | Apache 2.0 / MIT / $0 | Trace logging, faithfulness/hallucination scoring, and CI/CD prompt regression gates |

---

## 4. Dynamic Model Discovery Engine (Zero Hardcoding Policy)

**Strict Rule:** Application code, LangGraph nodes, prompt configs, and React components **never** reference raw vendor model names. All requests specify a **capability tier**:

* `tier:lightweight` — Lowest-cost, fastest chat + tool-calling model currently available (used for RAG query rewriting, doc chunk checks, and quick PR linting).
* `tier:balanced` — Mid-tier coding/reasoning model per active provider (used for deep security/logic PR reviews).
* `tier:free-fallback` — Zero-cost route (`openrouter/free` or local Ollama) triggered automatically on `429` rate limits or provider outages.
* `tier:embedding` — Lightweight embedding model for `pgvector` indexing.

### How Discovery Works (API-First, No HTML Scraping)
1. **Probe Active Keys Only:** Inspects `.env` for configured keys (`YOUR_GEMINI_API_KEY`, `YOUR_OPENAI_API_KEY`, `YOUR_ANTHROPIC_API_KEY`, `YOUR_OPENROUTER_API_KEY`, `YOUR_GROQ_API_KEY`, or local Ollama). Unconfigured providers are skipped cleanly.
2. **Poll Live Provider Endpoints:**
   * Gemini: `GET https://generativelanguage.googleapis.com/v1beta/models`
   * OpenAI: `GET https://api.openai.com/v1/models`
   * Anthropic: `GET https://api.anthropic.com/v1/models`
   * Groq: `GET https://api.groq.com/openai/v1/models`
   * OpenRouter: `GET https://openrouter.ai/api/v1/models?sort=pricing-low-to-high&supported_parameters=tools`
   * Local Ollama: `GET http://127.0.0.1:11434/api/tags`
3. **Cost & Capability Enrichment:** Joins discovered IDs against LiteLLM's live open-source `model_prices_and_context_window.json` registry (and OpenRouter metadata) to obtain exact token pricing, context window, and `mode`.
4. **Filter, Rank & Smoke-Test:**
   * Filters strictly for `chat` / `generateContent` + **tool-calling support** + context $\ge 32\text{k}$ (excluding audio, image, video, moderation, and deprecated models).
   * Runs a 5-token ping + dummy tool-call smoke test before promoting a model into Redis (`TTL: 12h`) as `VERIFIED`.
5. **CI Anti-Hardcoding Check:** A `pytest` static check scans `backend/app/` and `frontend/src/` and fails CI if any raw vendor model string is hardcoded outside test fixtures.

---

## 5. Custom MCP Server Design (`mcp_server/`)

### Exposed MCP Tools
1. `github_fetch_pr(repo_url: str, pr_number: int)` — Fetches PR metadata, changed files, unified diff, and base branch `README.md` / `/docs` via GitHub REST API (Redis-cached).
2. `rag_query_repo_docs(repo_id: str, query: str, top_k: int)` — Runs hybrid BM25 + `pgvector` search and returns ranked chunks with `[file §section]` citation IDs.
3. `verify_diff_line_numbers(diff_text: str, cited_file: str, cited_line: int)` — Deterministic anti-hallucination tool verifying that a flagged bug exists on a real line in the diff.
4. `run_static_code_checks(file_path: str, code: str)` — Runs lightweight AST/regex checks (hardcoded secrets, bare `except:`, missing auth decorators) at $0 LLM cost.
5. `github_post_approved_review(repo_url: str, pr_number: int, comments: list, approval_token: str)` — **Gated tool:** Rejects any call lacking a database-verified `hitl_approval_token`.

### Exposed MCP Resources
* `mergeguard://prompts/{template_name}` — Active standardized prompt templates.
* `mergeguard://models/active-tiers` — Live resolved model tiers & health status.
* `mergeguard://evals/latest-summary` — Latest Ragas & Promptfoo comparison scores.

---

## 6. Repository Directory Structure

```text
mergeguard-ai/
├── .antigravity/
│   ├── rules.md                     # Python 3.11, .venv, zero-hardcoding & architecture rules
│   └── hooks.json                   # Auto-run ruff, mypy, pytest & promptfoo on edits
├── .github/workflows/ci.yml         # Lint (ruff), typecheck (mypy), pytest, anti-hardcoding gate
├── .pre-commit-config.yaml          # Local pre-commit hooks (ruff, mypy, detect-secrets)
├── pyproject.toml                   # Python 3.11 pinned deps, ruff, mypy, pytest config
├── Makefile                         # Senior-dev shortcuts (make setup, make lint, make test, make up)
├── ARCHITECTURE.md                  # This file
├── SYSTEM_DESIGN_FLOW.md            # Step-by-step request & data flow
├── ANTIGRAVITY_CHECKLIST.md         # Granular build checklist
├── docker-compose.yml               # Postgres+pgvector, Mongo, Redis, LiteLLM, MLflow, MCP, API, UI
├── .env.example                     # Placeholder keys ONLY (never commit real secrets)
├── gateway/
│   └── litellm_config.yaml          # Generated/reloaded dynamically from active tiers
├── mcp_server/
│   ├── Dockerfile                   # python:3.11-slim non-root container
│   └── server.py                    # FastMCP server (GitHub, RAG, AST & HITL-gated tools)
├── backend/
│   ├── Dockerfile                   # python:3.11-slim non-root container
│   ├── alembic/                     # Versioned PostgreSQL + pgvector migrations
│   └── app/
│       ├── main.py                  # FastAPI lifespan, CORS, structlog, /health/{live,ready}
│       ├── core/                    # Settings (pydantic-settings), logging, security
│       ├── llm/                     # model_discovery.py (live API poller + smoke-tester + tier router)
│       ├── db/                      # Postgres (SQLAlchemy/pgvector), Mongo (Motor), Redis
│       ├── rag/                     # Markdown/code chunker, hybrid retriever, citation builder
│       ├── agents/                  # LangGraph state, nodes, MCP client adapter, HITL interrupt
│       ├── prompts/                 # Versioned YAML/Jinja2 prompt templates
│       └── api/v1/                  # reviews.py, rag.py, hitl.py, prompts.py, models.py, analytics.py
├── evals/
│   ├── golden_dataset.jsonl         # Ground-truth PR bug & doc-drift test cases
│   ├── ragas_eval.py                # Faithfulness, context precision & hallucination scorer
│   └── promptfoo.yaml               # Dynamic tier-based multi-model CI regression config
└── frontend/
    ├── Dockerfile
    ├── package.json
    └── src/
        ├── api/                     # Typed FastAPI + SSE client
        ├── components/              # DiffViewer, CitationDrawer, DynamicModelSelector, Charts
        └── pages/
            ├── ReviewWorkspace.tsx  # PR URL / Diff input + live LangGraph trace + Model Battle
            ├── HitlQueue.tsx        # Approve / Reject / Edit comments before GitHub posting
            ├── PromptLab.tsx        # Edit YAML templates & run Promptfoo evals
            └── Dashboards.tsx       # 3-in-1: Engineering BI | AI Evals | Infra & Cost Ops
```