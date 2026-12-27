# MergeGuard AI — Observed Model Limitations & Engineering Mitigations

This document records concrete LLM failure modes observed during automated evaluations and how MergeGuard AI mitigates them deterministically in code.

## 1. Diff Line-Number Hallucination on Multi-Hunk Diffs
- **Failure Mode:** Lightweight models occasionally miscount `@@ -old,+new @@` offsets and attribute a real bug to an out-of-range line number (e.g., line `9999`) or wrong file path.
- **Mitigation:** `hallucination_and_eval_guard` runs `mcp_server.tools.verify_diff_line_numbers()` against the parsed unified diff before any finding reaches the HITL queue, stripping invalid lines and incrementing `hallucination_flags`.

## 2. Citation Fabrication Under Sparse RAG Context
- **Failure Mode:** When retrieved documentation chunks do not directly mention a queried symbol, LLMs may invent plausible-looking `[FILE.md §Section, chunk_99]` tags.
- **Mitigation:** `CitedRAGService` and `hallucination_and_eval_guard` run `extract_bracketed_citations()` and verify every citation against the exact retrieved `citation_id` set, flagging ungrounded citations and enforcing `"Insufficient documentation"` refusal when context is empty.

## 3. Free-Tier Rate Limits (`429`) and Model Deprecations
- **Failure Mode:** Free-tier or newly deprecated provider endpoints frequently return HTTP `404` or `429 Too Many Requests`.
- **Mitigation:** `ModelRegistryService` runs a 5-token smoke-test gate before promoting primaries, and `LLMRouter` places failing models in a Redis circuit-breaker cooldown (`MODEL_COOLDOWN_SEC`) while failing over seamlessly to the next candidate in the tier chain.

## 4. JSON Schema Drift on Lightweight Models
- **Failure Mode:** Smaller models occasionally wrap JSON output in markdown fences (` ```json `) or emit trailing commentary that breaks strict `json.loads()`.
- **Mitigation:** `_parse_json_findings()` in `review_graph.py` strips code fences and degrades gracefully without crashing the LangGraph pipeline, while `PromptTemplateSpec` + Jinja2 `StrictUndefined` catch missing prompt variables before inference.

## 5. Cross-File Semantic Context Gaps in Single-Hunk Diffs
- **Failure Mode:** Inspecting a single diff hunk in isolation misses repository-wide contracts (e.g., `ERR_AUTH_401` in `API_SPEC.md` or `appuser` in `SECURITY_POLICY.md`).
- **Mitigation:** `index_and_retrieve_rag` executes hybrid RRF (`pgvector` cosine + PostgreSQL `tsvector` GIN) retrieval over indexed repository docs and injects cited chunks into both `code_review_v1` and `docs_drift_v1`.
