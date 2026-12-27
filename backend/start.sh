#!/usr/bin/env sh
set -eu

echo "[MergeGuard] Running Alembic migrations..."
alembic -c backend/alembic.ini upgrade head

if [ -f scripts/seed_docs.py ]; then
  echo "[MergeGuard] Seeding technical docs (idempotent)..."
  python scripts/seed_docs.py || echo "[MergeGuard] Warning: seed_docs.py skipped or failed; continuing startup."
fi

if [ -f scripts/seed_prompts.py ]; then
  echo "[MergeGuard] Seeding prompt templates (idempotent)..."
  python scripts/seed_prompts.py || echo "[MergeGuard] Warning: seed_prompts.py skipped or failed; continuing startup."
fi

echo "[MergeGuard] Starting Uvicorn on port ${PORT:-8000}..."
exec uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port "${PORT:-8000}"
