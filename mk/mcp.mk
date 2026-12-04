# Section 2: the MCP server, its clients, the Claude Code hooks and the v2 contract check.
# The MCP tools call the HTTP API: start it first with make serve (port 8000), or point
# PA_API_BASE_URL at a running one. The tests start their own API and need nothing running.

PA_API_BASE_URL ?= http://localhost:8000
MCP_CALLER_ID ?= advisor-01
MCP_INSPECTOR ?= @modelcontextprotocol/inspector@2.17.0
MCP_SERVER := $(RUN) python -m policy_advisor.mcp_server
export PA_API_BASE_URL

.PHONY: mcp-test mcp-inspect mcp-client mcp-raw mcp-server hooks-test contract-diff \
	contract-diff-python mcp-dryrun

mcp-test: ## MCP contract tests: server in memory, then over stdio; hooks; Claude Code settings
	$(RUN) python -m pytest tests/mcp -q -rs -p no:cacheprovider

mcp-inspect: ## MCP inspector (Node, npx) on the stdio server; the API must be running
	npx -y $(MCP_INSPECTOR) -e PA_API_BASE_URL=$(PA_API_BASE_URL) \
		-e PA_MCP_CALLER_ID=$(MCP_CALLER_ID) -- $(UV) run --frozen python -m policy_advisor.mcp_server

mcp-client: ## Python client: list every tool and call each one over stdio
	PA_MCP_CALLER_ID=$(MCP_CALLER_ID) $(PY) scripts/mcp_client.py

mcp-raw: ## Show the raw stdout of the server, line by line: JSON-RPC or not
	PA_MCP_CALLER_ID=$(MCP_CALLER_ID) $(PY) scripts/mcp_client.py --raw

mcp-server: ## Run the MCP server on stdio in this terminal (Ctrl-C to stop)
	PA_MCP_CALLER_ID=$(MCP_CALLER_ID) $(MCP_SERVER)

hooks-test: ## Run every Claude Code hook with sample tool calls, as Claude Code runs them
	$(RUN) python -m pytest tests/mcp/test_hooks.py -q -rs -p no:cacheprovider

contract-diff: ## v1 untouched, and v2 against v1: oasdiff in Docker, or the Python check without Docker
	$(PY) -m policy_advisor.mcp.contract_diff --engine auto

contract-diff-python: ## contract-diff with the Python structural check only (no Docker)
	$(PY) -m policy_advisor.mcp.contract_diff --engine python

mcp-dryrun: ## Live dry-run measurements (rule vs hook, description A/B); needs a model key
	$(PY) -m policy_advisor.mcp.dryrun all
