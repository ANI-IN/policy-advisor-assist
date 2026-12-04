# ADR 0004: Agents reach the service through an MCP server that calls the service's API, not the database

- Status: accepted
- Section: 2, CLAUDE.md, skills, hooks and MCP
- Code: `src/policy_advisor/mcp_server.py`, `.mcp.json`, `scripts/mcp_client.py`, `tests/mcp/`

## Context

Claude Code, the Python client in `scripts/mcp_client.py` and, on Day 2, a LangGraph agent all need the same capabilities: clauses in force on a date, a coverage decision, and clause search. Validation and entitlement checks already live in the HTTP API.

## Options

| Option | What it gives | What it costs |
|---|---|---|
| The agent calls the HTTP API directly | No extra process. | Every agent framework needs its own client code and tool descriptions; nothing describes the tools in one place. |
| An MCP server that reads the database | Fast; no running API needed. | Validation, entitlement and audit are bypassed or duplicated. A Section 5 access-control fix would have to be made twice. |
| An MCP server that calls the API | One tool contract for every client; the API stays the single place for validation and entitlement. | The API must be running (`make serve` or `make up`), and every tool call is an HTTP round trip. |

## Decision

The MCP server is built with the official MCP Python SDK 1.x (`mcp==1.30.0`, FastMCP) and calls the HTTP API at `PA_API_BASE_URL` with a scoped caller token. Its tools are `get_clauses_in_force`, `evaluate_coverage` and `search_clauses`, and its resource is `wording://{insurer}/{plan}/{version}`.

Transport is stdio: Claude Code starts the server from `.mcp.json`, and the Python client starts it the same way. Streamable HTTP is the better choice for one shared server used by many agents, where the server needs its own authentication. Day 1 runs one server per user on one machine, so stdio is used.

## Consequences

- stdout belongs to the protocol. A stray `print()` or a log line on stdout corrupts the stream, which is the planted failure in Section 2. Logs go to stderr.
- When Section 3 changes `search_clauses` from keyword to hybrid search, neither client changes and the MCP contract tests still pass.
- When Section 5 adds entitlement checks to the API, the MCP server needs no change.

## Evidence in the lab

`make mcp-test` at the end of Section 3, with hybrid search behind `search_clauses`, passes without any change to the clients or the contract tests. `make e2e` starts the server over stdio and checks that `search_clauses` and `evaluate_coverage` agree with the API on every tree that has the server, from Section 2 on.
