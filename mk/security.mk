# Section 5: security. make security runs every check; each also runs alone.
# make injection-live runs the injection set on the live model (the demo path, needs a key);
# make injection runs SimulatedInstructionFollower, a simulator and the CI and no-key fallback,
# and labels every rate it prints as a simulator result. gitleaks runs from its Docker image.

SECURITY := $(PY) -m policy_advisor.security
GITLEAKS_IMAGE ?= zricethezav/gitleaks:v8.30.1
export GITLEAKS_IMAGE

.PHONY: security injection injection-demo injection-live xcustomer pii-scan gitleaks \
	gitleaks-allowlist blocked-commit deps-check deps-allowlist blocked-package \
	security-hooks adversarial

security: ## Every security check: injection, cross-customer matrix, PII scan, gitleaks, dependencies
	@status=0; \
	for target in injection xcustomer pii-scan gitleaks deps-check; do \
		echo "== make $$target"; \
		$(MAKE) --no-print-directory $$target || { status=1; echo "== make $$target FAILED"; }; \
	done; \
	exit $$status

injection: ## The 20-variant injection set on the simulator (CI fallback): no fix, prompt-only, architectural, current tree
	$(SECURITY).injection

injection-demo: ## The planted document (V01) through each stage, with the advisor's answer
	$(SECURITY).injection --demo

injection-live: ## The variant set against the live model, the demo path (needs ANTHROPIC_API_KEY or OPENAI_API_KEY)
	$(SECURITY).live_injection $(INJECTION_LIVE_ARGS)

xcustomer: ## Cross-customer matrix: every synthetic caller against every policy route
	$(SECURITY).matrix

pii-scan: ## Aadhaar-format and PAN-format values in audit records, logs, the trace export and outputs
	$(SECURITY).pii_scan

gitleaks: ## gitleaks over the working tree (Docker image $(GITLEAKS_IMAGE))
	$(SECURITY).secrets_scan scan

gitleaks-allowlist: ## Rewrite the exact-text synthetic token allow-list from corpus/out/callers.json
	$(SECURITY).secrets_scan allowlist

blocked-commit: ## Demo: the pre-commit hook blocks a commit that adds a key (throwaway repo in var/)
	$(SECURITY).secrets_scan blocked-commit

deps-check: ## Every declared and locked package on the allow-list and from PyPI
	$(SECURITY).dependencies

deps-allowlist: ## Rewrite security/dependency_allowlist.txt from uv.lock (after a reviewed change)
	$(SECURITY).dependencies --write-allowlist

blocked-package: ## Demo: a pyproject that adds a package that does not exist on PyPI is blocked
	@mkdir -p var/security/blocked-package
	@sed 's/^dependencies = \[/dependencies = [\n    "policy-advisor-clause-sdk>=1.0",/' pyproject.toml \
		> var/security/blocked-package/pyproject.toml
	@if $(SECURITY).dependencies --pyproject var/security/blocked-package/pyproject.toml; then \
		echo "blocked-package demo: the package was NOT blocked"; exit 1; \
	else echo "blocked-package demo: blocked as expected"; fi

security-hooks: ## Use security/git-hooks (gitleaks on staged changes) for commits in this clone
	git config core.hooksPath security/git-hooks

adversarial: ## Regenerate security/injection_variants.json from corpus/adversarial.py
	$(PY) -m corpus.adversarial
