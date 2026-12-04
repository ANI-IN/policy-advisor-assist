# Section 4: review an AI-written PR and measure its tests with mutation testing.
#
# mutmut runs on Linux: on the lab VM, in WSL or in Colab it runs directly; anywhere else
# mutation/runner.py starts the python:3.12-slim container with Docker. Reports land in
# var/mutation/<label>/report.md and report.json.

MUTATE_BASE ?= start
MUTATE_WHERE ?= auto
MUTATE_JOBS ?= 0
MUTATE := $(PY) mutation/runner.py

.PHONY: mutate mutate-changed mutate-check mutate-results mutate-browse review-coverage reviewer

mutate: ## mutmut on the rules package and the portability module (Linux, or Docker)
	$(MUTATE) run --scope full --where $(MUTATE_WHERE) --jobs $(MUTATE_JOBS)

mutate-changed: ## mutmut on the in-scope modules changed since MUTATE_BASE (ADR 0007)
	$(MUTATE) run --scope changed --base $(MUTATE_BASE) --where $(MUTATE_WHERE) --jobs $(MUTATE_JOBS)

mutate-check: ## Scorecard: portability credit module at or above the threshold in mutation/mutmut.cfg
	$(MUTATE) run --scope check --where $(MUTATE_WHERE) --jobs $(MUTATE_JOBS)

mutate-results: ## Score and surviving mutants, with diffs, from the latest run
	$(MUTATE) results

mutate-browse: ## mutmut browse on the latest run (interactive)
	$(MUTATE) browse --where $(MUTATE_WHERE)

review-coverage: ## Line coverage of the portability package by tests/review
	$(RUN) python -m pytest tests/review -q -p no:cacheprovider \
		--cov=policy_advisor.portability --cov-report=term-missing

reviewer: ## Start the separate, read-only reviewer session (Claude Code)
	claude --settings review/reviewer/settings.json --permission-mode dontAsk \
		--append-system-prompt "$$(cat review/reviewer/instructions.md)" \
		"Review the change in this workspace against the start tag. Follow your reviewer instructions."
