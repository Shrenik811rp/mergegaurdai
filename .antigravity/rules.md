# MergeGuard AI — Permanent Project Guardrails

1. **Python 3.11 & `.venv` Only:**
   - All backend, MCP server, and evaluation code MUST run on Python 3.11 (`>=3.11,<3.12`) inside the repository-root `.venv`.
   - Never install dependencies globally or use another Python version.

2. **Zero Hardcoded LLM Model IDs:**
   - Never hardcode vendor model strings (e.g., `gpt-4*`, `gpt-5*`, `claude-3*`, `claude-4*`, `gemini-1.5*`, `gemini-2.0*`, `gemini-2.5*`, `llama-3*`) in `backend/app/` or `frontend/src/`.
   - Always route through capability tiers (`tier:lightweight`, `tier:balanced`, `tier:free-fallback`, `tier:embedding`) or live provider discovery APIs.

3. **Zero Secrets in Code or Git History:**
   - Never commit `.env`, API keys, tokens, or private keys.
   - `.env.example` may only contain `YOUR_*` placeholders.
   - Never log raw `SecretStr` values.

4. **Mandatory Verification Gates:**
   - Every phase MUST begin with environment/prerequisite pre-checks and end with automated verification tests (`ruff`, `mypy`, `pytest`, and `git status`).
   - Fix all failures before advancing to the next phase.
