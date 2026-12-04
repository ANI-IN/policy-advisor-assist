# policy-advisor-assist: one entry point for every section.
# Core targets live here and in mk/core.mk; each section adds its own mk/<area>.mk.
# Needs GNU make and uv. On Windows run make inside WSL, or call the commands directly.

SHELL := /bin/bash
UV ?= uv
RUN := $(UV) run --frozen
PY := $(RUN) python
COMPOSE ?= docker compose

.DEFAULT_GOAL := help

.PHONY: help install models seed test test-fast lint typecheck contract spec up down serve

help: ## List targets
	@grep -hE '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*## "}; {printf "  %-18s %s\n", $$1, $$2}'

install: ## Create .venv from uv.lock (runtime and dev dependencies)
	$(UV) sync --frozen

models: ## Download the embedding and reranker models into PA_MODELS_DIR (default var/models, once)
	$(PY) -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; from policy_advisor.settings import Settings; s = Settings(); d = str(s.models_dir); TextEmbedding(s.embeddings_model, cache_dir=d); TextCrossEncoder(s.reranker_model, cache_dir=d); print('models ready in ' + d)"

seed: ## Migrate the database and load the committed corpus (make corpus regenerates it)
	$(PY) -m alembic upgrade head
	$(PY) -m policy_advisor.store.seed

test: ## Every test on SQLite, Hypothesis on the fixed CI profile
	HYPOTHESIS_PROFILE=ci $(PY) -m pytest

test-fast: ## Quick loop: skip slow tests, stop at the first failure
	$(PY) -m pytest -m "not slow" -x -q

lint: ## ruff
	$(PY) -m ruff check .

typecheck: ## pyright
	$(PY) -m pyright

contract: ## Fail if openapi/v1.yaml differs from the code
	$(PY) -m policy_advisor.api.openapi --check

spec: ## List acceptance criteria and invariants that no test claims
	$(PY) specs/spec_coverage.py

up: ## Start the stack in Docker Compose and wait until healthy
	$(COMPOSE) up -d --build --wait

down: ## Stop the stack (data volumes are kept)
	$(COMPOSE) down

serve: ## Run the API locally on SQLite with reload
	$(PY) -m uvicorn --factory policy_advisor.api.app:create_app --reload --reload-dir src --port 8000 --no-access-log

-include mk/*.mk
