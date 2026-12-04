# Live models (decision 9): every demo that involves a model calls a live provider.
# Keys: ANTHROPIC_API_KEY and/or OPENAI_API_KEY (shell or .env). PA_LLM_PROVIDER=auto picks
# Anthropic first, then OpenAI; PA_LLM_MODEL overrides the model. Embeddings and the reranker
# stay local. Without a key: live-check exits 2 (SKIP), live-smoke prints SKIP and exits 0.

LIVE_ARGS ?=

.PHONY: live-check live-smoke

live-check: ## One tiny call per provider with a key: provider, model, latency, PASS or FAIL
	$(PY) -m policy_advisor.advisor.live check

live-smoke: ## Live end to end: 3 gold questions via /advisor/ask, the judge, the injection set
	$(PY) -m policy_advisor.advisor.live smoke $(LIVE_ARGS)
