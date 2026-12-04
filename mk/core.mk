# Core extras. The fixed target names are in the Makefile.

PG_TEST_URL ?= postgresql+psycopg://pa:pa-local-only@127.0.0.1:5432/pa_test

.PHONY: spec-coverage contract-update corpus migrate test-postgres format check

spec-coverage: spec ## Alias of spec (the name the design uses)

contract-update: ## Regenerate openapi/v1.yaml from the code; review the diff before committing
	$(PY) -m policy_advisor.api.openapi

corpus: ## Regenerate corpus/out only
	$(PY) -m corpus.generate --seed 7 --out corpus/out

migrate: ## Apply Alembic migrations to PA_DATABASE_URL
	$(PY) -m alembic upgrade head

test-postgres: ## Every test against Postgres 16 in Docker Compose (database pa_test)
	$(COMPOSE) up -d --wait postgres
	PA_TEST_DATABASE_URL=$(PG_TEST_URL) HYPOTHESIS_PROFILE=ci $(PY) -m pytest

format: ## Apply ruff's formatter and import sorting
	$(PY) -m ruff check --fix --select I .
	$(PY) -m ruff format .

check: lint typecheck contract spec test ## Everything CI runs for core
