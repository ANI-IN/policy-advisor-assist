# CLAUDE.md: policy-advisor-assist

A clause store and coverage decision service over synthetic health insurance wordings, built
for the acceler Day 1 lab. Every insurer, plan, policy, customer and token in this repository
is synthetic. Never add real insurer names, real wording text or real personal data.

This file is guidance. The rules marked **(enforced)** are also checked by a hook, a
permission or CI, and those checks win if this file and they disagree.

## Map

- `specs/`: PRD, the spec (`spec.md`, acceptance criteria `AC-*` and invariants `INV-*`), the
  spec template, the spec-quality and plan-review checklists.
- `src/policy_advisor/`: `domain/` (Pydantic models), `store/` (SQLAlchemy, append-only),
  `resolve/` (which clauses were in force on a date), `rules/` (the coverage engine),
  `api/` (FastAPI app, routes, problems, auth, extension points), `mcp_server.py` (MCP server
  over stdio). Later sections add `retrieval/`, `advisor/`, `portability/` and `security/`
  through `api/extensions.py`; core files do not change for them.
- `openapi/v1.yaml`: the published v1 contract, generated from the code.
  `openapi/v2.yaml`: the next contract version, where contract changes are written first.
- `tests/`: `acceptance/` (one test per AC id), `properties/` (Hypothesis, INV-1 to INV-5),
  `contract/`, `unit/`, `mcp/` (MCP server, client, hooks and settings); later sections add
  `retrieval/`, `advisor/`, `review/`, `security/` and `e2e/`.
- `corpus/`: the seeded generator and its committed output in `corpus/out/` (do not edit the
  output by hand).
- `.claude/`: settings (permissions and hooks), hook scripts, the `/spec-slice` skill.
- `.mcp.json`: the project's MCP server for Claude Code. `scripts/mcp_client.py`: the Python
  client.
- `sections/` (repository root only): one folder per Day 1 section (README, demos, lab
  starter files). `scripts/workspace.py` builds them into `workspaces/`, which is git-ignored.
  Do not edit a workspace's files back into `sections/` by hand.

## Commands

Run everything through uv from the repository root.

| Command | What it does |
|---|---|
| `make install` | Create `.venv` from `uv.lock` |
| `make test` | Every test, Hypothesis on the fixed `ci` profile |
| `make test-fast` | Skip slow tests, stop at the first failure |
| `make lint` / `make typecheck` | ruff / pyright |
| `make spec` | List acceptance criteria and invariants that no test claims |
| `make contract` | Fail if `openapi/v1.yaml` and the code differ |
| `make contract-diff` | Breaking-change check of `openapi/v2.yaml` against `openapi/v1.yaml` |
| `make serve` | Run the API on `http://localhost:8000` (the MCP tools call it) |
| `make mcp-test` | MCP contract tests: server in memory, then over stdio |
| `make mcp-inspect` | MCP inspector on the stdio server (needs Node) |
| `make scorecard` | One line per scorecard row, red or green |

Single test: `uv run --frozen python -m pytest tests/acceptance/test_resolution.py -q`.

## Workflow: spec first

1. Find or write the acceptance criterion in `specs/spec.md` before writing code. Use the
   `/spec-slice` skill for a new slice. A step that traces to no AC id is out of scope or a
   gap in the spec: stop and say which.
2. Plan in plan mode and check the plan against `specs/checklist.md`, section B.
3. Write the test first and mark it `@pytest.mark.spec("AC-...")`. Then the code.
4. Before you say you are done: `make test`, `make lint`, `make contract`, `make spec`.

## Contract changes

- Contract changes go in `openapi/v2.yaml`. Never edit, regenerate or overwrite
  `openapi/v1.yaml`, and do not run `make contract-update`. **(enforced in CI:
  `make contract-diff` fails when `openapi/v1.yaml` differs from the published file)**
- Write the change in `openapi/v2.yaml` first (spec first), then run `make contract-diff`. A
  breaking change needs a new major version in `info.version`.
- Until v2 is implemented the code serves v1, so code changes must keep `make contract` green.
  Later sections add routes only through extensions, which add to the contract and change no v1
  operation (AC-CON-02).

## Domain rules

- Which date: every rule that depends on time names its date. Clauses come from the wording
  version in force at the start of the policy term that contains the admission date, never
  "the latest version" and never "today" unless the question is about today.
- Money: payable amounts come only from `POST /coverage/evaluate` (the rules engine, ADR 0002).
  Never compute an amount from clause text, and never let a language model decide one.
- Stored wordings and endorsements are append-only. Nothing updates or deletes a clause row.
- Amounts are whole rupees; every division rounds down.
- Errors are RFC 9457 problems from `policy_advisor.api.problems`; add a new problem type
  rather than a bare `HTTPException`.

## Code conventions

- Python 3.12, type hints everywhere, Pydantic v2 models, ruff line length 100.
- Settings come from `policy_advisor.settings` (`PA_` environment variables). No secrets in
  code or in the repository. **(enforced: permissions deny reading and writing `.env`; hook
  `.claude/hooks/block_secret_reads.py`)**
- Logs are JSON lines through `policy_advisor.logging` and go to stderr. No claim notes,
  names, contact details, Aadhaar-format or PAN-format strings in logs or audit records.
- Dependencies are locked in `uv.lock`; do not add packages. **(enforced: permissions)**

## MCP server

- `src/policy_advisor/mcp_server.py`, MCP Python SDK 1.x (`mcp==1.30.0`, FastMCP).
- Tools call the HTTP API at `PA_API_BASE_URL` with the caller token; they never open the
  database (ADR 0004). Start the API with `make serve` first.
- stdout belongs to the protocol. Never `print()` or log to stdout in the server: anything
  that is not a JSON-RPC message corrupts the stream. Log to stderr.
- Every tool description says which date a date parameter is, and why. Amount questions go
  to `evaluate_coverage`.

## Guardrails in this repository

- Permissions (`.claude/settings.json`): allow the test, lint and contract commands; ask
  before commits and branch switches; deny `.env`, `uv.lock`, `corpus/out`, `git push`,
  network fetches and package installs. Permission rules match prefixes; they are a layer,
  not a sandbox.
- Hook scripts in `.claude/hooks/`; `.claude/settings.json` says which are registered.
  `guard_contract.py` (PreToolUse) blocks writes to `openapi/v1.yaml`;
  `block_secret_reads.py` (PreToolUse) blocks reading `.env`; `post_edit_check.py`
  (PostToolUse) runs ruff and the fast tests for each edited Python file.
- CI and the scorecard run the same checks for everyone on every push.
