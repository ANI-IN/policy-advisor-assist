# Section 3: retrieval, the advisor endpoint and its evaluation. Every target runs offline on
# the committed corpus and caches; `make models` (core Makefile) downloads the fastembed
# models into var/models for anything the caches do not cover.

.PHONY: evals evals-gate rag-test notebooks bundle

evals: ## Section 3: every configuration the deck compares, offline; writes evals/results/offline.{json,md}
	$(PY) -m evals.run

evals-gate: ## Section 3: release gate (PASS, REVIEW, BLOCK) for retrieval and the version filter
	$(PY) -m evals.gate retrieval
	$(PY) -m evals.gate version-filter

rag-test: ## Section 3: retrieval and advisor tests
	$(RUN) python -m pytest tests/retrieval tests/advisor -q

notebooks: ## Section 3: regenerate rag_lab.ipynb and rag_lab_completed.ipynb in sections/03-rag-and-vector-databases
	$(PY) -m evals.notebook

bundle: ## Section 3: the Colab data bundle (corpus, chunks, caches, questions, lab wheel) in var/bundle
	$(PY) -m evals.bundle --out var/bundle
