# Operations targets: end-to-end session, latency, environment check, scorecard.
# Owned by infra. The fixed names (e2e, perf, precheck, scorecard) are in CONTRACT section 7.

E2E_ARGS ?=
PERF_ARGS ?=
PRECHECK_ARGS ?=
SCORECARD_ARGS ?=

# precheck must run before the project environment exists, so it uses any Python 3.10 or later
# on PATH and only the standard library; uv's own Python is the last resort.
PRECHECK_PYTHON ?= $(shell for p in python3 python; do \
	$$p -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1 && { echo $$p; break; }; \
	done)

.PHONY: e2e e2e-compose perf perf-postgres precheck scorecard

e2e: ## End-to-end session: the running stack (make up) if any, else uvicorn on SQLite
	$(PY) scripts/e2e.py $(E2E_ARGS)

e2e-compose: ## End-to-end session in Docker Compose (Postgres, Qdrant); stops what it started
	$(PY) scripts/e2e.py --stack compose $(E2E_ARGS)

perf: ## p50 and p95 for evaluate and clauses, 500 requests each, on SQLite
	$(PY) scripts/perf.py --stack local $(PERF_ARGS)

perf-postgres: ## The same latency run against the Compose stack on Postgres 16
	$(PY) scripts/perf.py --stack compose $(PERF_ARGS)

precheck: ## Check this machine runs the lab toolchain (one line per check)
	@if [ -n "$(PRECHECK_PYTHON)" ]; then $(PRECHECK_PYTHON) scripts/precheck.py $(PRECHECK_ARGS); \
	else $(UV) run --no-project python scripts/precheck.py $(PRECHECK_ARGS); fi

scorecard: ## Run every scorecard row and print them section by section
	@$(PY) scripts/scorecard.py $(SCORECARD_ARGS)
