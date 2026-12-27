ifeq ($(OS),Windows_NT)
	VENV_BIN := .venv/Scripts
else
	VENV_BIN := .venv/bin
endif

RUFF := $(VENV_BIN)/ruff
MYPY := $(VENV_BIN)/mypy
PYTEST := $(VENV_BIN)/pytest
ALEMBIC := $(VENV_BIN)/alembic

.PHONY: lint typecheck test up down migrate verify-phase0 verify-phase1

lint:
	$(RUFF) check backend/

typecheck:
	$(MYPY) --config-file backend/pyproject.toml backend/app/

test:
	$(PYTEST) backend/tests/ -v

up:
	docker compose up -d

down:
	docker compose down

migrate:
	$(ALEMBIC) -c backend/alembic.ini upgrade head

verify-phase0:
	$(RUFF) check backend/
	$(MYPY) --config-file backend/pyproject.toml backend/app/
	$(PYTEST) backend/tests/test_phase0_foundation.py -v

verify-phase1: lint typecheck test
