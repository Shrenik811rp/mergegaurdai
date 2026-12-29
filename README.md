




# MergeGuard AI

MergeGuard AI is an automated code-review assistant for GitHub. It reads proposed code changes, checks them for bugs, security risks, and outdated documentation, writes and self-checks a suggested fix, and **always pauses for a human to approve, reject, or request changes** before posting anything back to GitHub.


> **Live App:** https://myprojectmergegaurdai.vercel.app · **API Docs (Swagger):** https://mergeguard-ai-backend.onrender.com/docs · **Health Check:** https://mergeguard-ai-backend.onrender.com/health/ready · **Metrics:** https://mergeguard-ai-backend.onrender.com/metrics
>
> **Try it with zero API keys:** MergeGuard includes a built-in **deterministic offline mode** (`offline/deterministic-agent`) and a preloaded sample change (`sample://mergeguard/demo`, PR #42). You can run the entire review pipeline, document search, patch self-check loop, and human approval queue locally without paying for AI services or connecting a live GitHub account.

---

https://github.com/user-attachments/assets/4f93a1bc-0fa6-4f93-820b-9f014600905c

## Table of Contents

1. [Plain-English Overview (No Tech Background Needed)](#plain-english-overview-no-tech-background-needed)
2. [ELI5 — Explain Like I'm 5](#eli5--explain-like-im-5)
3. [One End-to-End Walkthrough (Sample PR #42)](#one-end-to-end-walkthrough-sample-pr-42)
4. [Why MergeGuard Works This Way](#why-mergeguard-works-this-way)
5. [System Architecture (Technical Deep Dive)](#system-architecture-technical-deep-dive)
6. [Key Design Decisions & Trade-offs](#key-design-decisions--trade-offs)
7. [Web Application Screens & Example Inputs](#web-application-screens--example-inputs)
8. [API, MCP & Configuration Reference](#api-mcp--configuration-reference)
9. [Quickstart (Local Development)](#quickstart-local-development)
10. [Testing, Evaluations & Known Limitations](#testing-evaluations--known-limitations)
11. [Project Layout (Annotated Map for Future Reference)](#project-layout-annotated-map-for-future-reference)
12. [Cloud Deployment](#cloud-deployment)
13. [A–Z Term Index & Plain-English Glossary](#az-term-index--plain-english-glossary)
14. [References & Official Documentation](#references--official-documentation)

---

## Plain-English Overview (No Tech Background Needed)

Software teams constantly edit shared code. Before a developer's edit is merged into the main product, teammates review a **Pull Request (PR)**—a side-by-side summary of what lines were added, changed, or deleted.

Doing this well takes time, and basic AI review bots often cause *more* work instead of less:
- They leave comments on line numbers that were never changed (or don't even exist).
- They invent company rules that aren't in any handbook.
- They suggest "fixes" that accidentally introduce new bugs or break syntax.
- They post noisy, unapproved comments straight to public work threads.
- They crash whenever an AI vendor retires an older model name or temporarily blocks traffic.

**MergeGuard AI solves this by wrapping AI inside strict, rule-based double-checks.** Think of it as an assistant reviewer that:

1. **Reads the exact change** (a GitHub Pull Request, a single GitHub Commit, a local code edit on your computer, or the built-in sample change).
2. **Looks up the team's actual rulebooks** (uploaded technical docs and security policies) and saves exact page/section references.
3. **Runs automatic safety alarms** (deterministic checks that spot secrets/passwords, risky functions, and rule violations the exact same way every single time—no AI guessing).
4. **Asks an AI model to inspect the code and documentation**, letting it call approved lookup tools when it needs more context.
5. **Fact-checks the AI's work automatically**—throwing out any finding that points to the wrong line number or cites a rule that does not exist in the retrieved handbook pages.
6. **Writes and test-checks a suggested fix**—running syntax and security checks on its own proposed patch, and automatically retrying (up to 2 times) if its own fix fails a check.
7. **Stops and waits for a real human**—presenting the color-coded change, verified warnings, source citations, and self-checked patch so a person can click **Approve & Post**, **Reject**, or **Oppose & Ask AI to Revise** (sending it back with plain-English instructions to try again).

### Who This Project Is For
- **Developers & small teams** who want a second pair of eyes on code changes and outdated docs without letting a bot push code unsupervised.
- **Technical recruiters & hiring managers** evaluating end-to-end AI engineering: structured agent workflows, hybrid search, hallucination guards, durable pause/resume state, tool isolation, automated evaluation, and real cloud deployment.
- **Anyone learning modern AI apps** who wants one readable project showing how databases, search, prompts, AI models, safety guards, and web UIs actually fit together.

### What It Intentionally Does NOT Do
- It does **not** automatically commit or push code to your Git branch.
- It does **not** automatically resolve Git merge conflicts on its own.
- It does **not** post comments to GitHub without a verified, single-use human approval token (and even after approval, it runs in safe `dry_run_posted` mode if you haven't supplied a GitHub write token).

---

## ELI5 — Explain Like I'm 5

Imagine you and your friends run a **giant neighborhood cookbook**. Whenever someone wants to add a new recipe or change an old one, they write their edits on a **recipe card** (that's a **Pull Request**) and drop it in the inbox.

If you hire a super-fast helper robot that just glances at the card and shouts ideas, it might say: *"Fix line 999!"* (when the card only has 20 lines), or *"Our rules forbid butter!"* (making that rule up), or spill flour on the published book by editing it without asking.

**MergeGuard AI is like setting up a super careful editing desk for that cookbook:**

| Cookbook Story Piece | What It Actually Is in MergeGuard AI |
| --- | --- |
| **The new recipe card with green (added) and red (deleted) lines** | A **GitHub Pull Request / Unified Diff** |
| **The kitchen rulebook binder** (with sticky tabs for pages) | **Hybrid RAG** (PostgreSQL `pgvector` + `tsvector` searching uploaded docs like `SECURITY_POLICY.md` and `API_SPEC.md`) |
| **The smoke alarm & ingredient checklist** (always catches the exact same hazards, no guessing) | **Static Pre-check** (Python `ast` & regex scanner catching hardcoded secrets, `eval()`, SQL injection patterns, etc.) |
| **The smart assistant editor** reading the card and binder | **LLM Code & Docs Review** (using versioned **Prompt Templates** and **Tool Calling**) |
| **The strict fact-checker with a magnifying glass** who erases made-up line numbers or fake rulebook quotes | **`hallucination_and_eval_guard`** + **`verify_diff_line_numbers`** |
| **The test kitchen** where the editor writes a fixed recipe, tastes it twice if needed, and throws out bad batches | **Reflexion Auto-Fix Loop** (`generate_fix_patch` → `validate_fix_patch`, retrying up to 2 times) |
| **The "Wait for Head Chef" tray** (saves your place even if you turn off the lights and come back tomorrow) | **HITL Approval Gate** + **LangGraph `interrupt()`** + **`AsyncPostgresSaver`** checkpointing |
| **The Head Chef's stamp** (single-use ticket that unlocks the postbox) | **`approval_token`** checked inside **FastMCP** (`github_post_approved_review`) |
| **The "Try Again, Less Salt" note** from the Head Chef | **Oppose & Ask AI to Revise** (loops back to rewrite and re-verify the patch) |
| **The neat filing cabinet** (rows & columns for scores, tickets, and bookmarks) | **PostgreSQL 16 + `pgvector`** |
| **The big scrapbook box** (full raw cards, rulebooks, editor notes, and history logbook) | **MongoDB 7** |
| **Sticky notes on the fridge door** (super-fast reminders so you don't re-read the whole binder) | **Redis 7** cache & cooldown tracker |
| **The backup phone tree** (if the first assistant doesn't pick up, call the next one) | **Dynamic Multi-Model Router** (capability tiers + `429` failover) |
| **The locked pass-through window** so helpers only touch approved tools | **FastMCP Server** (5 tools + 3 read-only resources) |
| **The doorbell** that automatically wakes the desk up when mail arrives or a file changes | **GitHub Webhook** (`/api/v1/webhooks/github`) & local **Watcher script** (`scripts/watch_local.py`) |

---

## One End-to-End Walkthrough (Sample PR #42)

Here is what actually happens when a first-time visitor opens the app, clicks **Load Sample PR (#42)**, and clicks **Run Review**:

1. **You click Run Review.** The browser sends the job (`sample://mergeguard/demo`, PR `#42`) to the backend and opens a live stream (**Server-Sent Events / SSE**) so each stage lights up in real time.
2. **Stage 1 — Fetch PR & Diff (`fetch_pr_and_docs`):** The system pulls the sample change (which intentionally contains an authentication bug, a hardcoded secret pattern, and a changed API route whose doc wasn't updated). It saves the full raw diff in MongoDB and logs a review record in PostgreSQL.
3. **Stage 2 — Hybrid RAG Docs (`index_and_retrieve_rag`):** It searches the seeded project handbooks (`README.md`, `API_SPEC.md`, `SECURITY_POLICY.md`) by both *meaning* and *exact keywords* to pull matching rules (such as `ERR_AUTH_401` and the HITL approval-token policy).
4. **Stage 3 — Static Pre-Check (`static_precheck`):** A deterministic scanner checks the changed code for obvious security hazards like `eval()`, `exec()`, bare `except:`, SQL string interpolation, secrets, or hardcoded AI model IDs.
5. **Stage 4 — AI Code & Docs Review (`llm_code_and_docs_review`):** Versioned prompt checklists (`code_review_v1`, `docs_drift_v1`) are loaded from MongoDB and filled in. In live mode, the AI model (e.g., Gemini, OpenAI, Claude, OpenRouter, or local Ollama) reviews the diff and can make up to 3 tool calls to check extra docs or verify a line number. In offline mode, the deterministic agent synthesizes grounded findings with zero external API calls.
6. **Stage 5 — Hallucination & Eval Guard (`hallucination_and_eval_guard`):** Every finding is cross-checked against the *actual* changed line numbers in the diff and the *actual* retrieved doc citations. Anything invented is stripped out and counted under `hallucination_flags`.
7. **Stage 6 — Generate Fix Patch (`generate_fix_patch`):** Using the verified findings (plus any human revision instructions, if revised later), MergeGuard creates a concrete unified code patch.
8. **Stage 7 — Validate Fix Patch / Reflexion (`validate_fix_patch`):** It runs Python syntax (`ast`) and static security checks *on its own suggested patch*. If something is broken, it loops back to Stage 6 with the exact error message (up to 2 automatic retries).
9. **Stage 8 — HITL Approval Gate (`hitl_approval_gate`):** The workflow writes a `pending` ticket to PostgreSQL, saves its complete memory snapshot (`AsyncPostgresSaver`), and **pauses**. Even if the server restarts hours later, nothing is lost.
10. **You decide (Stage 9 — `execute_approved_action` or Revision Loop):**
    - Click **Approve & Post Review:** Mints a single-use `approval_token`, verifies it inside the MCP tool, posts to GitHub (or executes a safe `dry_run_posted` log when no write token is present), and writes an immutable entry to MongoDB `audit_logs`.
    - Click **Reject:** Marks the ticket rejected, skips posting to GitHub, and records the decision in `audit_logs`.
    - Click **Oppose & Ask AI to Revise** (in **HITL Queue**): Enter a short critique (e.g., *"Keep the existing function signature and only escape the HTML attributes"*). The paused workflow resumes, loops back to **Generate Fix Patch → Validate Fix Patch**, and presents **Revision #2** for sign-off.

*(Note: That is why the UI shows **8 live stages** during review up to the pause gate, with Stage 9 firing only after human sign-off.)*

---

## Why MergeGuard Works This Way

| Failure Mode in Naive PR Bots | How MergeGuard Handles It |
| --- | --- |
| **Hallucinated line numbers** on multi-hunk diffs | `verify_diff_line_numbers` parses unified diff headers (`@@ -a,b +c,d @@`) and drops any finding pointing outside actual changed/context lines. |
| **Ungrounded policy claims** | Hybrid RAG (`pgvector` + PostgreSQL `tsvector` with Reciprocal Rank Fusion) retrieves repo docs and checks every `[filename §section, chunk_N]` citation against the retrieved set. |
| **Broken model IDs & `429` rate limits** | Zero hardcoded vendor model names anywhere in application code (enforced in CI by `backend/tests/test_no_hardcoding.py`). Models are discovered at runtime, smoke-tested with a 5-token probe, routed by capability tier, and placed in Redis cooldown on `429`/`5xx` failure. |
| **Unverified auto-generated fixes** | A LangGraph Reflexion loop (`generate_fix_patch` → `validate_fix_patch`) checks generated patches with Python `ast` and static security rules, retrying up to 2 times with error feedback before human review. |
| **Lost state or unauthorized GitHub writes** | `AsyncPostgresSaver` checkpoints graph state in PostgreSQL at LangGraph `interrupt()`. Resuming hours later (even after a backend restart) mints a single-use `approval_token` checked server-side inside the FastMCP tool before posting. |
| **One-shot "take it or leave it" UX** | Reviewers can **Oppose & Ask AI to Revise** right inside the HITL Queue, feeding their engineering critique back into the paused graph to produce a newly validated patch revision. |

---

## System Architecture (Technical Deep Dive)

```mermaid
flowchart LR
    DEV["Developer / Local Watcher\n(watch_local.py)"]
    GH["GitHub\n(REST API + PR Webhooks)"]
    UI["React + TypeScript UI\n(SSE, HITL, Prompt Lab, Dashboards,\nAuto-Agents, Docs & Guide)"]
    API["FastAPI Backend\n(/api/v1/*, SSE, Webhooks, /metrics)"]
    LG["LangGraph + LangChain Agent\n(StateGraph, @tool Calling, Reflexion,\ninterrupt() Pause/Resume)"]
    ROUTER["Dynamic Multi-Model Router\n(Gemini, OpenAI, Claude, OpenRouter,\nOllama, Offline Fallback)"]
    MCP["FastMCP Server\n(5 Tools, 3 Read-Only Resources)"]
    PG[("PostgreSQL 16 + pgvector\n(Reviews, DocChunks HNSW/GIN,\nHITL, Evals, Checkpoints)")]
    MONGO[("MongoDB 7\n(Raw Diffs, Raw Docs, Prompts,\nTraces, Audit Logs)")]
    REDIS[("Redis 7\n(Model Registry, Cooldowns,\nRAG & PR Cache)")]

    UI -->|REST + SSE| API
    DEV -->|POST diff/review| API
    GH -->|PR Webhook| API
    API --> LG
    LG -->|Capability Tiers + 429/5xx Failover| ROUTER
    LG -->|LangChain @tool wrappers| MCP
    MCP --> GH
    MCP --> PG
    MCP --> MONGO
    MCP --> REDIS
    ROUTER --> REDIS
```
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
### Three Data Stores — What Lives Where and Why

Instead of forcing every kind of data into one tool (or deploying a separate vector database container), MergeGuard splits state cleanly across three stores:

| Store | What It Stores | Why It Fits |
| --- | --- | --- |
| **PostgreSQL 16 + `pgvector`** | Relational tables (`reviews`, `hitl_queue_items`, `eval_runs`, `doc_chunks` with **HNSW** vector index + **`tsvector` GIN** full-text index) and LangGraph checkpoint tables (`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`). | Guarantees ACID transactions, foreign keys, `UNIQUE` constraints on `thread_id` and `approval_token` (preventing double-posting), *and* runs hybrid vector + keyword search inside one database. |
| **MongoDB 7** | Flexible, variable-schema documents: `pr_diffs` (full raw diffs), `raw_docs` (lossless uploaded documentation), `prompt_templates` (versioned Jinja2 prompts), `agent_traces` (nested step-by-step tool traces), and `audit_logs` (immutable `DENIED` / `APPROVED_POST_EXECUTED` events). | Diffs, traces, and prompt versions vary widely in shape and size; storing them separately keeps PostgreSQL tables fast and normalized. |
| **Redis 7** | Cached GitHub PR payloads (`github_pr`), cached RAG answers (`rag_query`, versioned via `rag:cache_version`), discovered model registry (`model_registry`), and provider failure cooldown timers (`429`/`5xx` circuit breaker). | Sub-millisecond reads save GitHub API quota and paid LLM calls. Instrumented with Prometheus hit/miss counters so cache efficiency is measured, not guessed. |

### LangGraph `StateGraph` Pipeline (`backend/app/agents/review_graph.py`)

All workflow state lives in a typed `ReviewState(TypedDict, total=False)` (`backend/app/agents/state.py`) tracking inputs (`review_id`, `thread_id`, `repo_url`, `pr_number`, `model_tier`, `use_sample_fallback`), intermediate artifacts (`pr_payload`, `mongo_diff_id`, `rag_citations`, `static_findings`, `raw_llm_findings`, `docs_drift_findings`, `verified_findings`, `hallucination_flags`, `tool_call_trace`, `proposed_patch`, `patch_validation_passed`, `patch_retry_count`, `patch_validation_errors`, `resolved_model_id`, `telemetry`, `node_trace`), and HITL outputs (`hitl_item_id`, `hitl_decision`, `approval_token`, `reviewer_note`, `final_status`, `action_result`).

1. **`fetch_pr_and_docs`** — Invokes `github_fetch_pr` (Redis-cached; supports public GitHub PR URLs, single GitHub Commit URLs via `/commits/{sha}`, or `sample://` fallback). Saves raw diff to MongoDB `pr_diffs` and inserts/updates the `reviews` row (`status="in_progress"`).
2. **`index_and_retrieve_rag`** — Builds a query from changed filenames/symbols and calls `rag_query_repo_docs` to retrieve top-$K$ policy and spec chunks using Hybrid RRF.
3. **`static_precheck`** — Runs `run_static_code_checks` (Python `ast` + regex) on changed files to detect hardcoded secrets, `eval`/`exec`, `subprocess(..., shell=True)`, bare `except:`, SQL string interpolation, and hardcoded vendor LLM model IDs. Never crashes on invalid Python syntax—emits a `SYNTAX_ERROR` finding cleanly.
4. **`llm_code_and_docs_review`** — Loads versioned YAML/Jinja2 prompt templates (`code_review_v1`, `docs_drift_v1`) from MongoDB using Jinja2 `StrictUndefined` (fails fast if a required variable is missing) and builds prompts via `ChatPromptTemplate`. Calls `LLMRouter.complete_with_tools(..., tools=get_openai_tool_schemas())`. When the model requests tools, executes matching LangChain `@tool` wrappers from `MERGEGUARD_LC_TOOLS`, records `{tool_name, args, result_summary, latency_ms}` into `tool_call_trace`, and feeds `ToolMessage` results back (capped at **3 bounded tool-calling rounds**).
5. **`hallucination_and_eval_guard`** — Runs `verify_diff_line_numbers` on every LLM finding's `(file_path, line_number)` and validates every `[filename §section, chunk_N]` citation against `rag_citations`. Fabricated findings are stripped and counted in `hallucination_flags`; surviving findings merge with deterministic `static_findings` into `verified_findings`.
6. **`generate_fix_patch`** — Synthesizes a unified fix patch (`proposed_patch`) addressing verified findings (and incorporating `patch_validation_errors` or human revision notes on retries).
7. **`validate_fix_patch`** — Runs `lc_run_static_security_scan` + Python `ast` syntax validation on the generated patch. A **LangGraph conditional edge** routes back to `generate_fix_patch` if `patch_validation_passed == False` and `patch_retry_count < 2`.
8. **`hitl_approval_gate`** — Inserts a `pending` row in `hitl_queue_items` and calls LangGraph `interrupt(...)`, checkpointing full `ReviewState` to PostgreSQL via `AsyncPostgresSaver`.
9. **`execute_approved_action`** (or revision loop) — Resumes the paused `thread_id` with `Command(resume=...)`—even hours later after a backend restart:
   - **`approved`:** Mints/stores a single-use `approval_token`, calls `github_post_approved_review`, marks `Review.status = "completed"` and `HitlQueueItem.status = "approved"`, and persists full records to MongoDB `agent_traces` and `audit_logs`.
   - **`rejected`:** Skips GitHub posting, marks both rows `rejected`, and appends records to `agent_traces` and `audit_logs`.
   - **Revision requested ("Oppose & Ask AI to Revise"):** Routes via conditional edge back to `generate_fix_patch` → `validate_fix_patch` with the reviewer's critique and pauses again at `hitl_approval_gate` with the new validated revision.

### Hybrid RAG & Reciprocal Rank Fusion (RRF) (`backend/app/rag/`)

1. **Markdown-Aware Chunking (`chunker.py`):** Splits `.md`/`.txt` documents along `#` / `##` / `###` heading boundaries while keeping fenced code blocks intact. Preserves `file_name`, `section_heading`, `chunk_index`, `start_line`, and `end_line` under `RAG_CHUNK_MAX_CHARS` (`1200`) and `RAG_CHUNK_OVERLAP_CHARS` (`150`).
2. **Idempotent Dual-Store Ingestion (`ingest.py`):** Computes a SHA-256 `content_hash`. Unchanged files return `status="unchanged"` without re-embedding. Updated files upsert raw text into MongoDB `raw_docs`, replace chunks atomically in PostgreSQL `doc_chunks`, and bump Redis `rag:cache_version` to invalidate stale cached answers immediately.
3. **Embedding Dimension Normalization (`embeddings.py`):** Because Gemini, OpenAI, OpenRouter, Ollama, and local hash embeddings output different vector lengths, `EmbeddingService` projects/truncates or zero-pads and **L2-normalizes** every vector to `EMBEDDING_DIMENSION=768` (unit length). Providers can swap freely with **zero database schema migrations**. When offline, it falls back to `local/deterministic-hash`.
4. **Weighted Reciprocal Rank Fusion (`retriever.py`):** Pure semantic search can miss exact error codes like `ERR_AUTH_401`, while pure keyword search misses synonyms and paraphrases. MergeGuard runs both in PostgreSQL—**`pgvector` cosine distance (`<=>`)** and **`tsvector` GIN lexical search (`ts_rank_cd` with `websearch_to_tsquery`)**—and combines their 1-based rank positions:

```text
RRF_score(chunk) = (VECTOR_WEIGHT / (RRF_K + vector_rank))
                 + (LEXICAL_WEIGHT / (RRF_K + lexical_rank))

Defaults: VECTOR_WEIGHT = 0.6, LEXICAL_WEIGHT = 0.4, RRF_K = 60

Quick example:
- Chunk ranked #1 in BOTH vector and lexical search:
    0.6 / (60 + 1) + 0.4 / (60 + 1) = 0.0164
- Chunk ranked #1 in keyword search only (absent from vector top list):
    0.4 / (60 + 1)                  = 0.0066
```

5. **Citation Grounding Check (`service.py`):** Every retrieved chunk gets a deterministic ID: `[<file_name> §<section_heading>, chunk_<chunk_index>]`. The synthesizer must cite inline or reply `"Insufficient documentation"`. A deterministic parser extracts every bracketed citation from the output and populates `verified_citations`, `ungrounded_citations`, and `grounding_passed`.

### Dynamic Multi-Model Discovery & Zero Hardcoding (`backend/app/services/`)

Application code **never** calls a model by a hardcoded vendor name. Instead, callers request a **capability tier**:
- `tier:lightweight` — fast, low-cost extraction and quick checks
- `tier:balanced` — deeper code review, docs drift, and patch synthesis
- `tier:free-fallback` — `$0` fallback chain (e.g., free routes / offline fallback)
- `tier:embedding` — vector embedding model for RAG

`ModelDiscoveryService` polls only active provider `/models` endpoints in parallel, filters out non-chat/non-tool modalities, attaches live pricing metadata, runs a 5-token smoke-test probe on candidates, and caches the verified chain in Redis. If a provider returns `429` (rate limit) or `5xx` (server error), `LLMRouter` places that model in Redis cooldown (circuit breaker) and automatically fails over to the next candidate. When no keys exist, it degrades cleanly to `offline/deterministic-agent`.

### LangChain & FastMCP Tool Boundary (`backend/app/agents/lc_tools.py`, `mcp_server/`)

All side effects and retrieval primitives live behind **FastMCP** (`mcp_server/server.py`, `mcp_server/tools.py`), wrapped for LangChain tool-calling via `@tool` Pydantic schemas (`MERGEGUARD_LC_TOOLS` + `get_openai_tool_schemas()`):
- **FastMCP Tools (5):** `github_fetch_pr`, `rag_query_repo_docs`, `run_static_code_checks`, `verify_diff_line_numbers`, `github_post_approved_review`
- **LangChain `@tool` Wrappers (4):** `lc_fetch_github_pr`, `lc_query_technical_docs`, `lc_run_static_security_scan`, `lc_verify_diff_line`
- **FastMCP Read-Only Resources (3):** `mergeguard://prompts/{template_name}`, `mergeguard://models/active-tiers`, `mergeguard://evals/latest-summary`

Any unauthorized call to `github_post_approved_review` (missing, bogus, or `pending` token) logs a `DENIED` security event in MongoDB `audit_logs` and raises `PermissionError`.

---

## Key Design Decisions & Trade-offs

- **Explicit `StateGraph` over an autonomous ReAct loop:** Unbounded agent loops burn unpredictable tokens and can skip safety checks. A fixed graph guarantees every PR runs static checks, diff-line verification, patch validation, and the HITL gate in order—while still permitting bounded tool-calling (max 3 rounds) inside the review node when the model wants extra doc context.
- **PostgreSQL (`pgvector` + `tsvector`) instead of a separate vector DB:** Running relational state, HNSW vector search, GIN full-text search, and LangGraph checkpoints inside one Postgres instance removes an extra stateful service to operate and enables hybrid RRF retrieval with standard SQL transactions.
- **Embedding dimension normalization (`EMBEDDING_DIMENSION=768`):** Normalizing and L2-scaling every vector to a single configured dimension avoids costly `pgvector` re-indexing/migrations whenever embedding providers rotate.
- **Capability tiers instead of vendor model IDs:** Model deprecations happen constantly. Discovering models dynamically and enforcing zero hardcoding in CI (`test_no_hardcoding.py`) eliminates brittle string rot across backend, MCP, evals, and frontend.
- **Isolated FastMCP tool boundary:** Keeping GitHub access, RAG search, AST scanning, diff-line checking, and token-gated writes behind FastMCP enforces identical security boundaries whether invoked by LangGraph or any external MCP client.
- **Dual offline + live execution:** First-time visitors and CI pipelines can verify the entire architecture deterministically for `$0` without leaking keys, while adding keys to `.env` activates live multi-provider execution immediately.
- **Non-root Docker containers:** Both `backend/Dockerfile` and `mcp_server/Dockerfile` run as an unprivileged `appuser` to limit container blast radius.

---

## Web Application Screens & Example Inputs

The React + TypeScript frontend (`frontend/`) features an Obsidian/Carbon developer aesthetic (`Inter` + `JetBrains Mono` with `tabular-nums`), a custom 3D isometric cube preloader (`CubeLoader`), keyboard navigation shortcuts, a replayable first-time **Guided Tour** spotlight overlay, and a top-bar **`DynamicModelSelector`** showing resolved live models per tier, cost per 1M tokens, context window, health/cooldown status, and a manual **Refresh** button.

1. **Review Workspace (`1`)** — Paste a public GitHub PR URL (auto-fills PR #), a single GitHub Commit URL, pick a preset chip, or click **Load Sample PR (#42)**. Watch the 8-stage SSE pipeline stepper and live **Agent Activity Feed** stream in real time. Below the pipeline, inspect the collapsible **Tool-Call Trace** accordion, verified findings, and AST-verified **Fix Patch Viewer** (with **Copy Patch**), and trigger one-click **Approve & Post Review** / **Reject**. The side panel provides **Cited Technical Docs Q&A** with a **+ Ingest Technical Doc** drawer (`.md`/`.txt` upload or pasted Markdown).
2. **HITL Queue (`2`)** — Master-detail inbox with status filters (`All`, `Pending`, `Approved`, `Rejected`), color-coded unified diff viewer, verified findings and hallucination-guard counts, reviewer note box, **Approve & Post**, **Reject**, **Oppose & Ask AI to Revise**, and **Export Audit Log (JSON / CSV)**.
3. **Prompt Lab (`3`)** — Browse, edit, and save versioned Jinja2 prompt templates (`code_review_v1`, `docs_drift_v1`, `rag_qa_v1`) to MongoDB. Rejects raw vendor model IDs with HTTP `422`, validates missing variables with `StrictUndefined`, and provides a **Test Render** panel with a live LLM test option.
4. **Dashboards — 3-in-1 (`4`)** — Live Recharts visualizations powered by PostgreSQL, MongoDB, and Prometheus (no hardcoded dummy data):
   - *Engineering BI:* review volume, status split, findings caught, HITL approval rate, turnaround latency.
   - *AI Evals & Hallucination Guard:* eval runs, Ragas faithfulness, context precision, hallucination rate, and per-model latency/cost comparisons.
   - *Infra & Cost Ops:* Redis cache hit ratio, P50/P95 latency, estimated LLM spend, active tier mappings, and dependency health badges (`postgres`, `pgvector`, `mongodb`, `redis`, `model_registry`).
5. **Auto-Agents / Watchers (`5`)** — Copy-paste command for the local project watcher (`scripts/watch_local.py`), GitHub Webhook URL and setup instructions, and a live feed of autonomous background runs.
6. **Docs & Guide** — In-app walkthroughs and preset examples with **Try in Workspace** buttons.

### Example Inputs to Try

| Feature / Mode | What to Pass In | Example Input | What Happens |
| --- | --- | --- | --- |
| **Real GitHub PR** | Any public GitHub PR URL (auto-fills PR #) | `https://github.com/fastapi/fastapi/pull/17048` | Fetches live diff, retrieves matching docs via RAG, runs AST/security scans, calls active LLM with LangChain tools, strips hallucinated lines, generates + validates patch, pauses at HITL. |
| **Single Commit** | Any public GitHub Commit URL (PR # auto-disabled) | `https://github.com/Shrenik811rp/mergegaurdai/commit/<sha>` | Fetches `/commits/{sha}` diff and runs the full pipeline against that single commit. |
| **Built-in Sandbox** | Click **Load Sample PR (#42)** | `sample://mergeguard/demo` + PR `42` | Runs a guaranteed auth-bug, secret-pattern, and docs-drift scenario end to end in ~15 seconds. |
| **Docs Q&A / Custom Rule** | Question or `.md`/`.txt` upload | *"What triggers ERR_AUTH_401?"* or upload `SECURITY_RULES.md` containing *"Never allow `shell=True`."* | Indexes chunks into Postgres `pgvector` + MongoDB; future reviews enforce your custom rule with clickable `[filename §section, chunk_N]` citations. |
| **HITL Revision Loop** | Engineering critique in **HITL Queue** | *"Keep the existing function signature, only escape HTML attributes, and add a unit test assertion."* | Resumes the paused LangGraph thread via conditional edge back to `generate_fix_patch` → `validate_fix_patch` and outputs **Revision #2**. |
| **Prompt Lab Test** | Edit `code_review_v1` + test variables JSON | `{"repo": "demo/api", "pr_number": 42, "diff_text": "+ eval(user_input)", "rag_context": "No eval() allowed.", "static_findings": "eval detected line 1"}` | Strictly validates Jinja2 variables before saving a new MongoDB template version used by future reviews. |
| **Autonomous Local Watcher** | Run CLI pointed at any local Git folder | `python scripts/watch_local.py --repo /path/to/repo --api https://mergeguard-ai-backend.onrender.com/api/v1` | Watches `git diff` in the background, streams checks in your terminal, and queues verified patches in **HITL Queue**. |
| **GitHub Webhook** | Repo **Settings → Webhooks** | Payload URL: `https://mergeguard-ai-backend.onrender.com/api/v1/webhooks/github` · Event: `Pull requests` | Triggers automatically whenever a PR is opened or updated. |

---

## API, MCP & Configuration Reference

### API & FastMCP Surface

| Layer | Endpoints / Identifiers |
| --- | --- |
| **Reviews & Streaming** | `POST /api/v1/reviews/start`, `GET /api/v1/reviews`, `GET /api/v1/reviews/{id}`, `GET /api/v1/reviews/{id}/stream` (SSE) |
| **Autonomous Triggers** | `POST /api/v1/webhooks/github` (GitHub Pull Request webhook) |
| **HITL & Audit** | `GET /api/v1/hitl/queue`, `GET /api/v1/hitl/{item_id}`, `POST /api/v1/hitl/{item_id}/decision`, `GET /api/v1/hitl/audit-export?format=json\|csv` |
| **Hybrid RAG** | `POST /api/v1/rag/ingest`, `GET /api/v1/rag/documents`, `POST /api/v1/rag/query` |
| **Dynamic Models** | `GET /api/v1/models/available`, `GET /api/v1/models/tiers`, `POST /api/v1/models/refresh` |
| **Prompts & Analytics** | `GET/POST /api/v1/prompts`, `GET /api/v1/prompts/{name}`, `POST /api/v1/prompts/{name}/render`, `GET /api/v1/analytics/{bi\|ai\|infra}` |
| **Ops & Probes** | `GET /health/live`, `GET /health/ready`, `GET /metrics` (Prometheus) |
| **FastMCP Tools (5)** | `github_fetch_pr`, `rag_query_repo_docs`, `run_static_code_checks`, `verify_diff_line_numbers`, `github_post_approved_review` |
| **LangChain `@tool` Wrappers (4)** | `lc_fetch_github_pr`, `lc_query_technical_docs`, `lc_run_static_security_scan`, `lc_verify_diff_line` |
| **FastMCP Resources (3)** | `mergeguard://prompts/{template_name}`, `mergeguard://models/active-tiers`, `mergeguard://evals/latest-summary` |

### Key Environment Variables (`.env`)

| Variable | Default / Type | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Required (Postgres URI) | Async SQLAlchemy + `pgvector` + LangGraph checkpointing (`sslmode=require` auto-normalized for `asyncpg` and `psycopg`). |
| `MONGODB_URL` | Required (Mongo URI) | Raw diffs, raw docs, versioned prompts, agent traces, and immutable audit logs. |
| `REDIS_URL` | Required (Redis URI) | Model registry, cooldowns, and RAG/PR caching (`rediss://` TLS supported). |
| `CORS_ORIGINS` | Configured origin list | Allowed frontend origins for FastAPI `CORSMiddleware`. |
| `EMBEDDING_DIMENSION` | `768` | Target `pgvector` vector width (L2-normalized across any embedding provider). |
| `RAG_CHUNK_MAX_CHARS` / `RAG_CHUNK_OVERLAP_CHARS` | `1200` / `150` | Markdown-aware chunk sizing and overlap. |
| `RAG_TOP_K` / `RAG_RRF_K` | `5` / `60` | Retrieved chunk count and RRF rank-smoothing constant. |
| `RAG_VECTOR_WEIGHT` / `RAG_LEXICAL_WEIGHT` | `0.6` / `0.4` | Weighting between `pgvector` cosine rank and `tsvector` lexical rank. |
| `RAG_CACHE_TTL_SEC` / `GITHUB_PR_CACHE_TTL_SEC` | `1800` / `900` | Redis cache TTLs (seconds) for RAG queries and fetched PRs. |
| `GITHUB_API_BASE_URL` / `GITHUB_API_TIMEOUT_SEC` | `https://api.github.com` / `15.0` | GitHub REST endpoint and timeout configuration. |
| `MCP_SERVER_HOST` / `MCP_SERVER_PORT` | `0.0.0.0` / `8001` | FastMCP server bind settings (used with Compose `app` profile). |
| `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` | Optional | Enables live provider discovery and model routing; unconfigured providers are skipped automatically. |
| `OLLAMA_API_BASE_URL` | Optional | Local Ollama endpoint (bound strictly to `127.0.0.1` in Compose `local-llm` profile since Ollama has no default auth). |
| `GITHUB_TOKEN` | Optional | Raises GitHub REST API rate limits for public PRs; enables real PR review posting if granted write scope (otherwise runs in `dry_run_posted` mode). |
| `VITE_API_BASE_URL` | Frontend env (e.g., `/api/v1`) | Backend API URL for Vercel/production builds (no backend secrets belong in Vercel). |

---

## Quickstart (Local Development)

### Prerequisites
- Docker Desktop (or Docker Engine with Compose)
- Python 3.11 (`>=3.11,<3.12`)
- Node.js 20+

### 1. Clone and start backing services (Postgres/`pgvector`, MongoDB, Redis)

```bash
git clone [https://github.com/Shrenik811rp/mergegaurdai.git](https://github.com/Shrenik811rp/mergegaurdai.git)
cd mergegaurdai
cp .env.example .env
docker compose up -d --wait
```

*(Default branch is `master`. Optional Docker Compose profiles exist for `app`, `observability` / MLflow, and `local-llm` / Ollama so they don't consume RAM unless explicitly enabled.)*

### 2. Install backend, run database migrations, and seed sample docs & prompts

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

*(On Windows PowerShell, set `$env:VITE_PROXY_TARGET="http://127.0.0.1:8000"` before `npm run dev` if Vite needs an explicit proxy target.)*

Open `http://localhost:5173`. Swagger UI is at `http://localhost:8000/docs` and Prometheus metrics are at `http://localhost:8000/metrics`.

### 60-Second Offline Walkthrough
1. In **Review Workspace**, click **Load Sample PR (#42)** and **Run Review**. All 8 stages stream over SSE and pause at **HITL Approval Gate**.
2. Expand the **Tool-Call Trace** accordion and inspect the AST-verified fix patch.
3. Click **Approve & Post Review** (or open **HITL Queue** to inspect the color-coded unified diff, test **Oppose & Ask AI to Revise**, and export audit logs as JSON/CSV).
4. In **Cited Technical Docs Q&A**, ask *"What triggers ERR_AUTH_401?"* or click **+ Ingest Technical Doc** to upload a local `.md` file and test hybrid RRF citations.
5. Open **Dashboards** to inspect live BI, AI eval, and Redis cache metrics.

### Enabling Live LLM Providers (Optional)
Add any combination of keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `OLLAMA_API_BASE_URL`, `GITHUB_TOKEN`) to `.env`, restart `uvicorn`, and click **Refresh** in the top-right `DynamicModelSelector`.

---

## Testing, Evaluations & Known Limitations

With `.venv` active and Docker services running:

```bash
# Lint and strict static type checking (42 backend + MCP source files)
ruff check backend/ mcp_server/ scripts/ evals/
mypy --config-file backend/pyproject.toml backend/app/ mcp_server/

# Full backend, MCP, and zero-hardcoding suite (48 tests against live Postgres/Mongo/Redis)
pytest backend/tests/ mcp_server/tests/ -v

# Ragas-aligned groundedness evaluation (15-case golden dataset -> Postgres eval_runs + MLflow)
python evals/ragas_eval.py --mode deterministic

# Promptfoo capability-tier matrix (tier:lightweight vs tier:balanced)
npx --yes promptfoo@latest eval -c evals/promptfoo.yaml --no-cache

# Frontend typecheck and production bundle
cd frontend && npm run typecheck && npm run build
```

### Evaluation Coverage & Honest Trade-offs
- **Golden Dataset (`evals/golden_dataset.jsonl`):** 15 structured test cases split evenly across bug detection (5), security/HITL policy (5), and documentation drift (5).
- **Static CI Guard (`backend/tests/test_no_hardcoding.py`):** Fails CI if raw vendor LLM model IDs, static DB URLs, or hardcoded `localhost` / `127.0.0.1` strings appear inside `backend/app/`, `mcp_server/` (excluding tests), `evals/`, or `frontend/src/`.
- **Documented Failure Modes (`evals/MODEL_LIMITATIONS.md`):** Documents real LLM pitfalls—diff line-number drift on multi-hunk patches, citation fabrication under sparse context, lightweight-model JSON schema drift, free-tier `429` bursts, and cross-file context gaps in single-hunk diffs—paired with the code-level mitigation for each.
- **Last Verified Baseline:** 48/48 `pytest` passing, 0 `ruff` or strict `mypy` errors across 42 backend/MCP files, clean frontend TypeScript check and Vite production bundle, and zero hardcoding violations.

---

## Project Layout (Annotated Map for Future Reference)

```text
.
├── .github/workflows/ci.yml      # Automated CI checks (lint, mypy, offline tests, conditional frontend build)
├── backend/
│   ├── alembic/                  # Database schema migrations (0001_enable_pgvector, 0002_core_tables)
│   ├── app/
│   │   ├── agents/
│   │   │   ├── state.py          # Typed ReviewState dictionary passed across every LangGraph node
│   │   │   ├── review_graph.py   # Full StateGraph, Reflexion patch loop, AsyncPostgresSaver interrupt()
│   │   │   └── lc_tools.py       # 4 LangChain @tool wrappers + dynamic OpenAI-style tool schema exporter
│   │   ├── api/                  # FastAPI routes: reviews (SSE), hitl, rag, models, prompts, analytics, health, webhooks
│   │   ├── core/                 # pydantic-settings env config & structlog structured logging
│   │   ├── db/                   # Async SQLAlchemy ORM (Postgres), MongoDB collections, RedisCache + Prometheus counters
│   │   ├── prompts/              # Jinja2 StrictUndefined registry + versioned YAML templates (code_review_v1, docs_drift_v1, rag_qa_v1)
│   │   ├── rag/                  # Markdown chunker, dimension-normalized embeddings, dual-store ingest, RRF retriever, cited QA service
│   │   └── services/             # ModelDiscoveryService, ModelRegistryService, LLMRouter (complete_with_tools + failover)
│   ├── tests/                    # Infrastructure, DB, discovery, RAG, graph/Reflexion, API, evals, no-hardcoding guard
│   └── Dockerfile                # Multi-stage non-root python:3.11-slim build (appuser)
├── mcp_server/
│   ├── server.py                 # FastMCP server exposing 5 tools + 3 read-only resources
│   ├── tools.py                  # GitHub PR/commit fetch, RAG bridge, AST scanner, diff-line verifier, HITL poster
│   ├── tests/                    # MCP tool tests & strict approval_token security tests
│   └── Dockerfile                # Non-root MCP container
├── evals/
│   ├── golden_dataset.jsonl      # 15 bug / security / docs-drift evaluation cases
│   ├── ragas_eval.py             # Faithfulness, context precision, hallucination scorer -> Postgres eval_runs + MLflow
│   ├── promptfoo.yaml            # Dynamic tier:lightweight vs tier:balanced comparison config
│   ├── promptfoo_provider.py     # Custom zero-hardcoding Python provider for Promptfoo
│   └── MODEL_LIMITATIONS.md      # Documented failure modes and exact engineering mitigations
├── frontend/                     # React + TypeScript + Vite + Tailwind + Recharts (Vercel-ready)
│   └── src/
│       ├── api/client.ts         # Strictly typed API client (REST + SSE)
│       ├── types/api.ts          # TypeScript response/request interfaces
│       ├── components/           # DynamicModelSelector, CubeLoader (3D isometric preloader), tour/nav shell
│       └── pages/                # ReviewWorkspace, HitlQueue, PromptLab, Dashboards, Auto-Agents, Docs & Guide
├── scripts/
│   ├── seed_docs.py              # Idempotently seeds README.md, API_SPEC.md, SECURITY_POLICY.md
│   ├── seed_prompts.py           # Idempotently seeds versioned YAML prompt templates into MongoDB
│   └── watch_local.py            # Background CLI watcher that sends local git diffs to MergeGuard
├── docker-compose.yml            # Postgres 16 (pgvector), MongoDB 7, Redis 7 + optional app/observability/local-llm profiles
└── render.yaml                   # Render Docker deployment blueprint
```

---

## Cloud Deployment

The project splits cleanly across free managed tiers without exposing backend secrets to the browser:

- **Frontend (Vercel):** Root Directory = `frontend`, env var `VITE_API_BASE_URL=https://mergeguard-ai-backend.onrender.com/api/v1` (zero LLM keys or DB URIs in Vercel).
- **Backend (Render Docker):** Configured via [`render.yaml`](render.yaml) and [`backend/Dockerfile`](backend/Dockerfile) with `/health/live` health checks.
- **Managed Data Plane:** Neon PostgreSQL (`DATABASE_URL` with `sslmode=require`, auto-normalized for `asyncpg` and `psycopg`), MongoDB Atlas M0 (`MONGODB_URL` with `mongodb+srv://`), and Upstash Redis (`REDIS_URL` over `rediss://` TLS).

*Note: Repository slug and Vercel URL currently use `mergegaurdai` (with `au`). If you ever rename the GitHub repository to `mergeguard-ai`, update the `git clone` URL, Render/Vercel bindings, and webhook URL to match.*

---

## A–Z Term Index & Plain-English Glossary

### Quick A–Z Index
- **A:** `Agent` · `Alembic` · `API` · `approval_token` · `AST (Abstract Syntax Tree)` · `Audit Log`
- **C:** `Cache Hit Ratio` · `Capability Tier` · `Checkpointer` · `CI (Continuous Integration)` · `Circuit Breaker` · `Citation Grounding` · `Conditional Edge` · `Context Precision` · `CORS` · `Cosine Distance` · `CSV`
- **D:** `Deterministic` · `Diff / Unified Diff` · `Docker / Container` · `Docs Drift` · `Dry Run`
- **E:** `Embedding` · `Embedding Dimension Normalization` · `Eval / Evaluation Suite`
- **F:** `Faithfulness` · `FastAPI` · `FastMCP`
- **G:** `GIN Index` · `Golden Dataset` · `Graph (StateGraph)`
- **H:** `Hallucination` · `HITL (Human-in-the-Loop)` · `HNSW` · `Hunk` · `Hybrid RAG`
- **I:** `Idempotency` · `interrupt()`
- **J:** `Jinja2 / StrictUndefined` · `JSON`
- **L:** `L2 Normalization` · `LangChain` · `LangGraph` · `Latency (P50 / P95)` · `Lexical Search / tsvector` · `LLM (Large Language Model)`
- **M:** `MCP (Model Context Protocol)` · `MLflow` · `MongoDB / NoSQL`
- **O:** `Offline Fallback` · `ORM`
- **P:** `Patch` · `pgvector` · `PostgreSQL / SQL` · `PR (Pull Request)` · `Prometheus` · `Promptfoo` · `Prompt Template` · `Pydantic`
- **R:** `RAG` · `Ragas` · `Rate Limit (429)` · `ReAct` · `Redis` · `Reflexion Loop` · `Regex` · `REST` · `RRF (Reciprocal Rank Fusion)`
- **S:** `SHA-256` · `SSE (Server-Sent Events)` · `StateGraph` · `Static Analysis` · `Swagger / OpenAPI`
- **T:** `Thread ID` · `TLS` · `Token` · `Tool Calling`
- **V:** `Vector / Vector Search`
- **W:** `Webhook`
- **Y:** `YAML`

### Glossary by Topic

#### AI, Agents & Prompting

| Term | Plain-English / Layman Meaning | Where It Shows Up in MergeGuard |
| --- | --- | --- |
| **Agent (Agentic AI)** | Unlike a simple Q&A chatbot that replies once and forgets, an agent follows multiple steps, uses external tools, checks its own work, remembers progress, and can pause for human approval before acting. | The full MergeGuard workflow in `backend/app/agents/review_graph.py`. |
| **LLM (Large Language Model)** | The AI brain (like Gemini, OpenAI GPT, Anthropic Claude, or local Llama via Ollama) that reads text/code and writes analysis or patches. It is *probabilistic*—smart, but capable of making mistakes. | Routed dynamically through `LLMRouter` (`llm_router.py`). |
| **Token** | Roughly a word-piece (about ¾ of an English word). AI providers charge and enforce speed limits by tokens read and written. | Cost-per-1M-tokens display in `DynamicModelSelector` and the 5-token smoke test probe. |
| **Capability Tier** | A job description label (`lightweight`, `balanced`, `free-fallback`, `embedding`) used instead of naming a specific vendor model, so the app never breaks when models retire. | `ModelRegistryService` and Prompt Lab templates. |
| **Hallucination** | When an AI confidently states something false or invented—like referencing line 999 of a 20-line change or citing a rulebook section that doesn't exist. | Caught and stripped by `hallucination_and_eval_guard` and `verify_diff_line_numbers`. |
| **Citation Grounding** | Checking automatically that every quoted source (`[filename §section, chunk_N]`) actually came from the real document chunks retrieved for this question. | `backend/app/rag/service.py` (`verified_citations` vs. `ungrounded_citations`). |
| **Deterministic** | Always produces the exact same output given the same input—no randomness or AI guessing. Used for safety checks, line-number math, and offline demos. | `static_precheck`, `verify_diff_line_numbers`, and `offline/deterministic-agent`. |
| **Tool Calling** | Letting an AI model ask the server to run a specific helper function (e.g., "search docs for `ERR_AUTH_401`"), wait for the real result, and use that result in its answer. | `LLMRouter.complete_with_tools()` + 4 LangChain `@tool` wrappers (max 3 rounds). |
| **LangChain** | A popular Python framework for defining prompts (`ChatPromptTemplate`), tool schemas (`@tool`), and message loops cleanly across different AI vendors. | `backend/app/agents/lc_tools.py` (`MERGEGUARD_LC_TOOLS`). |
| **LangGraph / `StateGraph`** | A library for wiring AI steps into a strict flowchart where every step reads and updates shared memory (`ReviewState`), supports loops (`Reflexion`), and can pause/resume safely. | `backend/app/agents/review_graph.py`. |
| **ReAct** | A common agent pattern ("Reason → Act → Repeat") where an AI freely decides what to do next in a loop. MergeGuard intentionally uses a fixed `StateGraph` instead so safety steps can never be skipped. | Explained in Design Decisions & Trade-offs. |
| **Conditional Edge** | A branching arrow in a flowchart ("if the patch failed checks and retries < 2, loop back to fix it; otherwise move to approval"). | `validate_fix_patch` retry loop and **Oppose & Ask AI to Revise** loop. |
| **Reflexion Loop** | A self-critique pattern where the AI generates output, an automated checker grades it, and the AI rewrites its work using the exact error feedback before showing a human. | `generate_fix_patch` → `validate_fix_patch` (up to 2 automatic retries). |
| **`interrupt()` & Checkpointer** | Freezing a running workflow mid-flight, saving its exact memory to a database (`AsyncPostgresSaver`), and picking up days later at the exact same spot—even after a server restart. | `hitl_approval_gate` pauses using `interrupt()`; Approve/Reject resumes via `Command(resume=...)`. |
| **HITL (Human-in-the-Loop)** | Keeping a real person as the final decision-maker before an AI takes a real-world action (like posting a review comment to GitHub). | **HITL Queue** screen, `hitl_queue_items` table, and `approval_token`. |
| **Prompt Template / YAML / Jinja2** | Saved, versioned instruction cards with fillable blanks (like `{{ diff_text }}`). YAML stores metadata cleanly; Jinja2 fills in the blanks. `StrictUndefined` throws an error if a blank is left empty instead of silently passing broken text to the AI. | `backend/app/prompts/` (`code_review_v1`, `docs_drift_v1`, `rag_qa_v1`) and **Prompt Lab**. |
| **Offline Fallback** | A built-in mode that mimics the full workflow deterministically without needing internet access or paid AI keys. | `offline/deterministic-agent` and `local/deterministic-hash` embeddings. |

#### Search, Memory & Databases

| Term | Plain-English / Layman Meaning | Where It Shows Up in MergeGuard |
| --- | --- | --- |
| **RAG (Retrieval-Augmented Generation)** | Letting an AI "open the manual" before answering: search your own docs first, hand the relevant excerpts to the AI, and tell it to answer *only* from those excerpts. | **Cited Technical Docs Q&A** and Stage 2 of PR review. |
| **Hybrid RAG** | Combining two search styles at once: *meaning* search (finds related ideas even with different wording) and *exact keyword* search (never misses error codes like `ERR_AUTH_401`). | `backend/app/rag/retriever.py`. |
| **Embedding / Vector / Vector Search** | Turning a paragraph of text into a long list of numbers (a vector) that captures its *meaning*. Similar meanings land close together numerically so computers can search by concept. | `EmbeddingService` and PostgreSQL `pgvector` `doc_chunks` table. |
| **Embedding Dimension Normalization & L2 Normalization** | Making sure every number-list has the exact same length (768 numbers) and total scale (unit length = 1.0) so switching AI vendors doesn't break the database column. | `EMBEDDING_DIMENSION=768` in `backend/app/rag/embeddings.py`. |
| **Cosine Distance (`<=>`)** | A math way to measure how closely two meaning-vectors point in the same direction (smaller angle = more similar meaning). | Vector ranking query inside `pgvector`. |
| **Lexical Search / `tsvector` / GIN Index** | Traditional word-matching search (like Ctrl+F, upgraded to handle word stems like *run/running*). `GIN` is a fast book-index structure built for searching words quickly. | PostgreSQL `search_vector` column on `doc_chunks`. |
| **HNSW (Hierarchical Navigable Small World)** | A clever map-like index for vectors so searching millions of paragraphs takes milliseconds instead of checking every single one slowly. | Index on `doc_chunks` in PostgreSQL (`pgvector`). |
| **RRF (Reciprocal Rank Fusion)** | A simple, fair formula for merging two ranked search lists (meaning rank + keyword rank) so chunks that score well in *both* rise to the top. | `RAG_RRF_K=60`, `0.6` vector + `0.4` lexical weights. |
| **PostgreSQL / SQL / `pgvector`** | A rock-solid spreadsheet-style relational database storing linked rows and columns (`SQL`). `pgvector` is an add-on that lets it also store and search AI vectors. | Reviews, doc chunks, eval runs, HITL queue, checkpoints (Neon in cloud). |
| **MongoDB / NoSQL** | A flexible document database that stores JSON-like folders without forcing every item into identical columns—ideal for raw diffs, traces, and evolving prompt templates. | `pr_diffs`, `raw_docs`, `prompt_templates`, `agent_traces`, `audit_logs` (Atlas in cloud). |
| **Redis / Cache Hit Ratio** | Ultra-fast temporary memory (like sticky notes on a desk). Cache hit ratio = percentage of questions answered from cache without re-calling slow/expensive APIs. | `github_pr`, `rag_query`, `model_registry` namespaces + cooldown timers (Upstash in cloud). |
| **ORM / SQLAlchemy / Alembic** | An ORM lets Python code talk to SQL tables using normal Python classes instead of raw SQL strings everywhere. Alembic tracks step-by-step table-layout changes ("migrations") safely. | `backend/app/db/models.py` and `backend/alembic/`. |
| **SHA-256 / Idempotency** | SHA-256 makes a unique digital fingerprint of a file. *Idempotent* means running the exact same action twice gives the same clean result without creating duplicates (e.g., skipping re-embedding if the file fingerprint didn't change). | `ingest.py`, `scripts/seed_docs.py`, `scripts/seed_prompts.py`, and unique `thread_id`. |

#### Code, Git, Protocols & Security

| Term | Plain-English / Layman Meaning | Where It Shows Up in MergeGuard |
| --- | --- | --- |
| **Pull Request (PR) / Commit** | A **commit** is one saved snapshot of code changes. A **PR** is a formal request asking teammates to review one or more commits before merging them into the main codebase. | Primary inputs to **Review Workspace** and **Auto-Agents**. |
| **Unified Diff / Hunk / Patch** | A **diff** shows exactly what changed (`-` red deleted lines, `+` green added lines). A **hunk** is one changed block starting with `@@ -a,b +c,d @@`. A **patch** is a diff you can apply to fix code. | Diff viewer in **HITL Queue**, `verify_diff_line_numbers`, and `proposed_patch`. |
| **Docs Drift** | When code changes (like renaming an API route or error code) but the manuals and documentation are forgotten and left outdated. | `docs_drift_v1` prompt template & review findings. |
| **AST (Abstract Syntax Tree) / Static Analysis** | Turning source code into a grammar tree so a program can inspect its exact structure *without running it*—catching risky code like `eval()`, bare `except:`, or syntax bugs reliably. | `run_static_code_checks` and `validate_fix_patch`. |
| **Regex (Regular Expression)** | A pattern-matching recipe for spotting specific text shapes (like leaked API keys, `password = "..."`, or raw vendor model strings). | `static_precheck` and `test_no_hardcoding.py`. |
| **MCP (Model Context Protocol) / FastMCP** | An open standard plug-socket that lets AI agents connect to external tools and read-only data safely through one consistent boundary. FastMCP is the Python library implementing it. | `mcp_server/server.py` (5 tools, 3 resources). |
| **`approval_token` & Audit Log** | A one-time secret ticket created only when a human approves a review. An **audit log** is a permanent, append-only history proving who approved/rejected what and when. | Checked in `github_post_approved_review`; logged in MongoDB `audit_logs` (JSON/CSV export). |
| **Dry Run (`dry_run_posted`)** | Practicing the final step safely without actually sending comments to a live public GitHub thread (used when no write-capable `GITHUB_TOKEN` is supplied). | `github_post_approved_review`. |
| **Hardcoded Secrets / Non-Root Container** | Never baking passwords or API keys directly into code (use `.env` instead). Running Docker as a restricted user (`appuser`) limits damage if a container is ever attacked. | `static_precheck`, `backend/Dockerfile`, `mcp_server/Dockerfile`. |

#### Web, APIs, Cloud & Operations

| Term | Plain-English / Layman Meaning | Where It Shows Up in MergeGuard |
| --- | --- | --- |
| **API / REST / FastAPI / Swagger** | An **API** is the waiter carrying requests between the website and backend server. **REST** uses standard web addresses and verbs (`GET`, `POST`). **FastAPI** is the Python server framework, which auto-builds interactive **Swagger** docs at `/docs`. | `backend/app/api/` and `https://mergeguard-ai-backend.onrender.com/docs`. |
| **SSE (Server-Sent Events)** | A one-way live pipe from server to browser so each pipeline step lights up the instant it finishes instead of freezing on a loading spinner until the end. | `GET /api/v1/reviews/{id}/stream`. |
| **Webhook** | A reverse doorbell: instead of MergeGuard constantly asking GitHub *"Anything new?"*, GitHub automatically rings MergeGuard's URL the second a PR is opened or updated. | `POST /api/v1/webhooks/github`. |
| **CORS (Cross-Origin Resource Sharing)** | A browser security rule controlling which website domain (e.g., Vercel) is allowed to talk to a backend hosted on a different domain (e.g., Render). | `CORS_ORIGINS` setting in `backend/app/core/config.py`. |
| **Circuit Breaker / Rate Limit (`429`)** | Error **`429`** means *"slow down, too many requests."* A **circuit breaker** temporarily pauses calls to a struggling provider (placing it in Redis cooldown) and shifts traffic to a healthy backup. | `LLMRouter` failover logic. |
| **Docker / Container / Compose** | Packing software and all its dependencies into portable, identical boxes (**containers**) so *"it works on my laptop"* works everywhere. **Compose** starts all boxes together with one command. | `docker-compose.yml`, `backend/Dockerfile`, `mcp_server/Dockerfile`. |
| **Pydantic / TypeScript** | Strict shape-checkers: Pydantic validates incoming/outgoing data in Python; TypeScript checks data types in frontend JavaScript before users ever see bugs. | `backend/app/core/config.py`, `frontend/src/types/api.ts`. |
| **Prometheus / Latency (P50 / P95)** | **Prometheus** collects live app counters (requests, errors, cache hits). **P50** (median) = typical speed; **P95** = speed experienced by the slowest 5% of requests (catches frustrating spikes). | `/metrics` endpoint and **Infra & Cost Ops** dashboard. |
| **JSON / CSV** | Standard text formats for moving data. **JSON** handles nested structures (like diffs/traces); **CSV** opens straight in Excel or Google Sheets. | Audit log export in **HITL Queue** and Prompt Lab test variables. |
| **TLS (`rediss://`, `sslmode=require`)** | Encryption that scrambles traffic traveling between Vercel, Render, Neon, MongoDB Atlas, and Upstash so no one in transit can eavesdrop. | Cloud deployment connection strings. |

#### Testing & AI Evaluation

| Term | Plain-English / Layman Meaning | Where It Shows Up in MergeGuard |
| --- | --- | --- |
| **CI (Continuous Integration)** | An automated bouncer on GitHub that runs linting, type checks, and tests on every code push so broken or hardcoded code gets caught early. | `.github/workflows/ci.yml` + `test_no_hardcoding.py`. |
| **Golden Dataset** | A curated answer key of realistic test cases with known right answers used to grade whether changes actually made the AI better or worse. | `evals/golden_dataset.jsonl` (15 bug/security/docs cases). |
| **Eval Suite / Ragas / Faithfulness / Context Precision** | Automated grading for AI outputs. **Faithfulness** measures whether claims stick strictly to retrieved docs (no invented facts). **Context precision** measures whether search actually surfaced the useful chunks near the top. | `evals/ragas_eval.py` → `eval_runs` table & **AI Evals** dashboard. |
| **Promptfoo** | An open-source testing tool that runs the same prompts across multiple capability tiers side by side (`tier:lightweight` vs. `tier:balanced`) to compare quality and format compliance. | `evals/promptfoo.yaml` & `evals/promptfoo_provider.py`. |
| **MLflow** | An open-source lab notebook for tracking AI evaluation runs, parameters, scores, and artifacts over time. | Logged alongside Postgres `eval_runs` by `evals/ragas_eval.py`. |
| **Thread ID** | The unique tracking number tying one review run, its saved Postgres checkpoint, and its human approval item together 1-to-1 so double-clicking Approve can never post twice. | `hitl_queue_items.thread_id` (`UNIQUE`). |

---

## References & Official Documentation

### Foundational Papers & Standards
- **RAG (Retrieval-Augmented Generation):** Lewis, P. et al. (2020), *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*.
- **Reciprocal Rank Fusion (RRF):** Cormack, G. V., Clarke, C. L. A., & Büttcher, S. (2009), *Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods*.
- **ReAct Pattern:** Yao, S. et al. (2022), *ReAct: Synergizing Reasoning and Acting in Language Models*.
- **Reflexion Self-Correction:** Shinn, N. et al. (2023), *Reflexion: Language Agents with Verbal Reinforcement Learning*.
- **Model Context Protocol (MCP):** [https://modelcontextprotocol.io](https://modelcontextprotocol.io)
- **Unified Diff Format:** GNU Diffutils Documentation (`@@ -a,b +c,d @@` hunk format)

### Official Technology Documentation
- **Backend & Python:** [FastAPI](https://fastapi.tiangolo.com) · [Python `ast` Module](https://docs.python.org/3/library/ast.html) · [Pydantic](https://docs.pydantic.dev) · [SQLAlchemy](https://docs.sqlalchemy.org) · [Alembic](https://alembic.sqlalchemy.org) · [Jinja2](https://jinja.palletsprojects.com)
- **Agent Orchestration:** [LangGraph](https://langchain-ai.github.io/langgraph) · [LangChain](https://python.langchain.com)
- **Data & Caching:** [PostgreSQL Full-Text Search](https://www.postgresql.org/docs/16/textsearch.html) · [`pgvector`](https://github.com/pgvector/pgvector) · [MongoDB](https://www.mongodb.com/docs) · [Redis](https://redis.io/docs)
- **Frontend:** [React](https://react.dev) · [TypeScript](https://www.typescriptlang.org/docs) · [Vite](https://vite.dev) · [Tailwind CSS](https://tailwindcss.com/docs) · [Recharts](https://recharts.org)
- **GitHub APIs:** [GitHub REST API](https://docs.github.com/en/rest) · [GitHub Webhooks](https://docs.github.com/en/webhooks)
- **Testing, Evals & Ops:** [Docker Compose](https://docs.docker.com/compose) · [Prometheus](https://prometheus.io/docs) · [Ragas](https://docs.ragas.io) · [Promptfoo](https://www.promptfoo.dev/docs) · [MLflow](https://mlflow.org/docs) · [pytest](https://docs.pytest.org) · [Ruff](https://docs.astral.sh/ruff) · [mypy](https://mypy.readthedocs.io)
