# MergeGuard AI — Detailed System Design & End-to-End Flow

This document traces **every single step, API call, dynamic model resolution, database read/write, MCP tool invocation, evaluation check, and HITL checkpoint** from user input to final response and dashboard telemetry.

---

## 0. Startup & Background Dynamic Model Discovery Flow

Before any user request arrives (and every 12 hours via background task, or on-demand via `POST /api/v1/models/refresh`):

1. **FastAPI Lifespan (`app/main.py`)** initializes async pools for PostgreSQL, MongoDB, and Redis, then invokes `ModelDiscoveryService.refresh_registry()`.
2. **Provider Probing (`app/llm/model_discovery.py`):**
   * Reads configured API keys from `.env` (`pydantic-settings`).
   * Concurrently (`asyncio.gather`) calls each active provider's native `/models` endpoint (Gemini `v1beta/models`, OpenAI `/v1/models`, Anthropic `/v1/models`, Groq, OpenRouter `/api/v1/models`, and local Ollama `/api/tags` if reachable).
3. **Cost & Capability Enrichment:**
   * Fetches LiteLLM's `model_prices_and_context_window.json` (cached in Redis for 24h) and maps input/output cost per 1M tokens, context window, and `mode`.
4. **Filtering & Ranking:**
   * Drops non-chat, non-tool-calling, audio/image/video, and deprecated models.
   * Ranks candidates into capability tiers:
     * `tier:lightweight` → lowest `(input_cost + output_cost)` with context $\ge 32\text{k}$ (preferring active free-tier providers).
     * `tier:balanced` → best mid-tier coding/reasoning model per configured provider.
     * `tier:free-fallback` → `openrouter/free` or local Ollama.
5. **Smoke-Test Gate:**
   * Sends a 5-token `"ping"` with a dummy tool schema to the top candidate for each tier.
   * On HTTP 200, writes the resolved `{tier -> provider/model_id, cost, context, status: "VERIFIED"}` map into **Redis** (`models:registry:active`) and logs a structured `structlog` event.
   * On 404/429/timeout, automatically promotes the next ranked candidate.

---

## 1. End-to-End Request Lifecycle (PR Review Flow)

### Step 1: User Input (React Frontend)
1. Frontend fetches `GET /api/v1/models/available` to populate the **Dynamic Model Selector** with live discovered tiers/models, token costs, and `VERIFIED` badges.
2. User opens **Review Workspace** (`ReviewWorkspace.tsx`), pastes a public GitHub PR URL (or clicks **Load Sample PR**), picks a capability tier (e.g., `tier:lightweight` vs. `tier:balanced`), and selects a prompt template.
3. Frontend sends `POST /api/v1/reviews/start` with an auto-generated `X-Request-ID` header:
   ```json
   {
     "pr_url": "https://github.com/org/repo/pull/42",
     "primary_tier": "tier:lightweight",
     "compare_tier": "tier:balanced",
     "template_id": "code-review-v1.2"
   }
   ```
4. Backend creates `review_id` and `thread_id` in **PostgreSQL** (`reviews`, status=`RUNNING`) and returns `{ "review_id": "rev_101", "thread_id": "thr_9f2a" }`.
5. Frontend opens an **SSE Stream** (`GET /api/v1/reviews/rev_101/stream`) for real-time node progress.

---

### Step 2: LangGraph Orchestration & Custom MCP Tool Calls

FastAPI invokes the compiled **LangGraph StateGraph** (`app/agents/review_graph.py`) backed by `PostgresSaver`.

#### Node 1: `fetch_pr_and_docs` (Custom MCP Server)
* Calls MCP tool `github_fetch_pr(repo_url, pr_number)`.
* Checks **Redis** (`gh:pr:{repo}:{pr_number}`); on miss, calls GitHub REST API, stores raw diff in **MongoDB** (`pr_diffs`), caches in **Redis** (TTL 15m), and emits SSE progress.

#### Node 2: `index_and_retrieve_rag` (Dockerized RAG Pipeline)
* Resolves `tier:embedding` from Redis; indexes new/changed Markdown docs into **PostgreSQL (`pgvector`)** (`doc_chunks`) and full text into **MongoDB** (`raw_docs`).
* Calls MCP tool `rag_query_repo_docs(repo_id, query=diff_summary, top_k=5)` using **Hybrid Search** (BM25 + `pgvector` cosine similarity `<=>`).
* Returns top-K chunks with deterministic `[filename §section, chunk_N]` citations.

#### Node 3: `static_precheck` (Zero-Cost Deterministic Guardrail)
* Calls MCP tool `run_static_code_checks(file_path, code)` to catch hardcoded secrets, bare `except:`, and syntax issues before spending any LLM tokens.

#### Node 4: `llm_code_and_docs_review` (Dynamic Tier Routing via LiteLLM)
* Loads versioned YAML/Jinja2 template from **MongoDB** (`prompt_templates`).
* Resolves `primary_tier` → concrete `VERIFIED` model ID from **Redis** (`models:registry:active`).
* Sends OpenAI-compatible request to **LiteLLM Proxy** (`POST http://litellm:4000/v1/chat/completions`):
  * **Redis Cache Check:** Returns cached response immediately if identical prompt/diff was already evaluated.
  * **Automatic 429 Failover:** If the resolved primary model returns `429` or times out, LiteLLM/Router automatically falls back to `tier:free-fallback` and increments the Prometheus `llm_failover_total` counter.
* Validates structured JSON output via Pydantic v2 and logs trace, latency, token count, and dynamic USD cost to **MLflow** and **MongoDB** (`agent_traces`).

#### Node 5: `hallucination_and_eval_guard` (Automated Verification)
1. **Deterministic Diff Verification (MCP Tool):** Calls `verify_diff_line_numbers()` for every flagged bug. Any hallucinated filename or line number is flagged (`hallucination_detected = True`).
2. **RAG Faithfulness Check:** Verifies every `[doc §section]` citation matches a retrieved chunk and computes `faithfulness_score` (0.0 – 1.0).
* Persists evaluation metrics to **PostgreSQL** (`eval_runs`).

#### Node 6: `hitl_approval_gate` (LangGraph `interrupt()`)
* Pauses graph execution via `interrupt(payload)` and persists state in PostgreSQL (`checkpoints`).
* Inserts a `PENDING` record into **PostgreSQL** (`hitl_queue`) with proposed PR comments, doc-drift patches, eval scores, and resolved model metadata.
* Emits SSE `{ "node": "hitl_approval_gate", "status": "paused_for_human", "hitl_id": "hitl_301" }`.

---

### Step 3: Human-in-the-Loop (HITL) Verification & Resume

1. Reviewer opens **HITL Approval Queue** (`HitlQueue.tsx`), reviews side-by-side diffs, citations, and hallucination badges, and clicks **Approve & Post** or **Reject**.
2. Frontend sends `POST /api/v1/hitl/hitl_301/decision`.
3. Backend updates `hitl_queue` in **PostgreSQL**, writes an immutable record to **MongoDB** (`audit_logs`), and resumes the paused LangGraph thread via `Command(resume=decision)`.
4. **Final Node (`execute_approved_action`):**
   * If `APPROVED`: Calls gated MCP tool `github_post_approved_review()` with the database-signed `approval_token` (or records simulated post in Sandbox Mode).
   * If `REJECTED`: Closes review without touching GitHub and records feedback for prompt iteration.

---

## 2. Core REST API Contract (`FastAPI /api/v1`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health/live` & `/health/ready` | Liveness and dependency readiness probes (Postgres, Mongo, Redis, Model Registry). |
| `GET` | `/api/v1/models/available` | Returns live discovered models, active tier assignments, costs, and `VERIFIED` status. |
| `POST` | `/api/v1/models/refresh` | Triggers immediate re-discovery and smoke-testing of available provider models. |
| `POST` | `/api/v1/reviews/start` | Starts a LangGraph PR review using capability tiers; returns `review_id` & `thread_id`. |
| `GET` | `/api/v1/reviews/{id}/stream` | Server-Sent Events (SSE) stream of live LangGraph node updates. |
| `POST` | `/api/v1/rag/ingest` & `/query` | Indexes technical docs into `pgvector` + MongoDB and runs cited hybrid Q&A. |
| `GET/POST` | `/api/v1/hitl/queue` & `/{id}/decision` | Lists pending HITL items and approves/rejects to resume LangGraph threads. |
| `GET/POST` | `/api/v1/prompts` | Lists, versions, and tests standardized YAML prompt templates. |
| `POST` | `/api/v1/evals/run` | Runs Promptfoo/Ragas suite against `golden_dataset.jsonl` using active tiers. |
| `GET` | `/api/v1/analytics/{bi,ai,infra}` | Feeds the 3-in-1 Engineering BI, AI Evals, and Infra/Cost AIOps dashboards. |