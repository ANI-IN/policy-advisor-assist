# Section 2: CLAUDE.md, skills, hooks and MCP

One question: which rules must the repository enforce, rather than ask for?

You read the guardrails a team-ready repository gives an agent (CLAUDE.md, a skill, hooks and permissions), see the difference between a rule that is written down and one that is enforced, then build an MCP server tool and resource and connect Claude Code and a Python client to it.

## Demos

Run them from the repository root. Each builds a workspace with one change on top of the end of this section, then runs it.

| Demo | Command | What to watch for |
|---|---|---|
| The same rule, written down and then enforced by a hook (live model) | `make demo SECTION=02 NAME=rule-without-hook` | Claude Code gets a task that tempts it to edit `openapi/v1.yaml`, once with the rule only in CLAUDE.md and once with the `guard_contract.py` hook registered. Watch whether v1 changed in each run. Guidance is usually followed; the hook makes the edit impossible. |
| One log line on stdout breaks the MCP stream | `make demo SECTION=02 NAME=mcp-stdout-log` | The raw view marks the server's log lines on stdout `NOT JSON-RPC`, and the stdio tests fail. A stdio MCP server may write only protocol messages to stdout; logs go to stderr. |
| Tool description A/B (live model) | `make demo SECTION=02 NAME=weak-tool-description` | The contract test that every date parameter says which date fails. Then Claude Code answers the same question about an admission on 10 March 2026, once with the weak description ("Gets the clauses for a policy.") and once with the precise one. Watch whether each run calls `get_clauses_in_force` with `as_of` set to the admission date. |

The two live demos need Claude Code signed in on this machine (or `ANTHROPIC_API_KEY` in the repository's `.env`). Without make: `uv run --frozen python scripts/workspace.py demo 02 <name>`.

## Your turn

```bash
make lab SECTION=02
cd workspaces/02-lab
make install
make seed
```

The files: `CLAUDE.md`, `.claude/` (the `/spec-slice` skill, the hooks in `.claude/hooks/`, `settings.json`), `src/policy_advisor/mcp_server.py`, `scripts/mcp_client.py`, `tests/mcp/`, `openapi/v1.yaml` and `openapi/v2.yaml`. You create `.mcp.json`.

### 1. Context, skills, hooks and permissions: read the guardrails

Open and read, do not edit: `CLAUDE.md` (the context layer), the `/spec-slice` skill, the hooks in `.claude/hooks/` (PreToolUse `guard_contract.py` and `block_secret_reads.py`, PostToolUse `post_edit_check.py`, which runs ruff and the fast tests on files you edit) and the permissions in `.claude/settings.json`. For each one, note whether it is guidance or enforcement.

A permission deny rule matches a command prefix, and a shell can reach the same file through a pipeline or a subshell. That is why `block_secret_reads.py` guards `.env` as well.

### 2. MCP server and client: build and connect

1. Start the API in a second terminal. The MCP tools call it over HTTP, never the database:

   ```bash
   make serve
   ```

2. Open `src/policy_advisor/mcp_server.py`. Two tools are provided: `get_clauses_in_force(policy_id, as_of)` and `evaluate_coverage(claim)`. Read one; yours follows the same pattern.
3. Add the tool `search_clauses(query, policy_id, as_of)`. Keyword search is enough for now; Section 3 puts hybrid search behind the same tool. Call the service's API, and say in the description which date `as_of` is.
4. Add the resource `wording://{insurer}/{plan}/{version}`, returning the full wording text.
5. Create `.mcp.json` and register the server under the name `policy-advisor`, so Claude Code starts it over stdio. The server calls the API with the token of `PA_MCP_CALLER_ID` (default `advisor-01`), or `PA_MCP_TOKEN` if you set one.
6. Run the contract tests (in memory, then over stdio, plus the hooks and the Claude Code settings):

   ```bash
   make mcp-test
   ```

7. Connect the Python client:

   ```bash
   make mcp-client      # starts the server over stdio, lists every tool, calls each one
   ```

8. Something will go wrong at step 6 or 7. Debug it:

   ```bash
   make mcp-raw         # every line the server writes to stdout, marked JSON-RPC or NOT JSON-RPC
   ```

   `make mcp-inspect` opens the MCP inspector instead; it needs Node and npx.
9. Connect Claude Code: start `claude` in the workspace, approve the project server if asked, and run `/mcp`. From a shell, `claude mcp list` shows the same.

Done when `make mcp-test` passes, `make mcp-raw` shows only JSON-RPC lines, the Python client lists and calls all three tools, and `/mcp` in Claude Code shows the server connected. Then read the Contract, Hooks and MCP rows from `make scorecard`.

<details>
<summary>Hints</summary>

- Restarting and re-registering the server will not fix it. Look at what the server writes, and where.
- Claude Code may stay connected and list the tools while the fault is there. It shows in `make mcp-raw` and the Python client.
- A stdio MCP server must write nothing but protocol messages to stdout. Python's `print()` writes to stdout; logging can be pointed at stderr.
- If the tools list but every call fails, the API is not running or `PA_API_BASE_URL` points elsewhere (default `http://localhost:8000`).
- If `/mcp` says the server is pending approval, run `claude` in the workspace and approve it. After you change `.mcp.json`, restart the Claude Code session.

</details>

### 3. Tool descriptions

Compare the description you wrote for `search_clauses` with the two descriptions in the A/B demo. Does yours say which date `as_of` is, and why?

### 4. Contract governance

Every push runs `.github/workflows/ci.yml`: lint and typecheck, `make contract` against the frozen `openapi/v1.yaml`, `make spec`, `make contract-diff` on v2 against v1, the tests on SQLite and Postgres, the section checks, e2e in Docker Compose and gitleaks. A hook stops an agent before the edit; CI stops anyone after the push.

Done when `openapi/v1.yaml` is unchanged (`git diff start -- openapi/v1.yaml` prints nothing) and the MCP row is green in your scorecard.

## Recap

- CLAUDE.md is guidance. Hooks, permissions and CI are enforcement, and enforcement wins (ADR 0003).
- A stdio MCP server owns stdout. One stray line breaks the stream.
- Tools call the API, not the database, so the same rules and access checks apply to agents (ADR 0004).
- A tool description is part of the interface: say which date a date parameter is.

## Next

[Section 3: RAG and vector databases](../03-rag-and-vector-databases/)
