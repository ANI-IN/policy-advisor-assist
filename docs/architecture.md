# Architecture

policy-advisor-assist stores insurer policy wordings as versioned clause trees, resolves which clauses were in force for a policy on a date, decides whether a hospitalisation claim is covered and for how much, and answers advisors' questions with citations. Every insurer, plan, policy, customer and token is synthetic. The service is a teaching artifact and is not approved for real customer data.

## Components

```mermaid
flowchart LR
    subgraph clients[Clients]
        CC[Claude Code]
        PY[scripts/mcp_client.py]
        HTTP[HTTP callers<br/>advisors, tests, make e2e]
    end
    subgraph mcp[MCP server, stdio]
        MS[mcp_server.py<br/>get_clauses_in_force<br/>evaluate_coverage<br/>search_clauses<br/>wording:// resource]
    end
    subgraph api[FastAPI service]
        MW[Middleware<br/>request id, JSON logs,<br/>Idempotency-Key, problems]
        AUTH[auth<br/>bearer token to Caller]
        GUARD[policy_guards<br/>entitlement, Section 5]
        ROUTES[Core routes<br/>/wordings /policies<br/>/coverage/evaluate /audit]
        ADV["POST /advisor/ask<br/>Section 3"]
        PORT["GET /policies/{id}/portability-credit<br/>Section 4"]
        RES[resolve<br/>clauses in force on a date]
        RULES[rules engine<br/>decision and payable]
        RET[retrieval<br/>dense, BM25, RRF,<br/>rerank, version filter]
    end
    subgraph data[Storage]
        DB[(Clause store<br/>Postgres 16 or SQLite)]
        QD[(Qdrant<br/>server or local mode)]
        MOD[[Local models<br/>var/models]]
    end
    CC -- stdio --> MS
    PY -- stdio --> MS
    MS -- HTTP with a scoped token --> MW
    HTTP --> MW
    MW --> AUTH --> GUARD
    GUARD --> ROUTES
    GUARD --> ADV
    GUARD --> PORT
    ROUTES --> RES --> DB
    ROUTES --> RULES
    ADV --> RET --> QD
    RET --> MOD
    ADV -- money questions --> RULES
    PORT --> RULES
```

| Part | Where | What it does |
|---|---|---|
| Domain models | `src/policy_advisor/domain/` | Pydantic v2 models for wordings, clauses, endorsements, policies, claims, decisions and audit records. The OpenAPI contract is generated from them. |
| Store | `src/policy_advisor/store/`, `migrations/` | SQLAlchemy over Postgres 16 or SQLite with the same models; Alembic migrations. Wordings and endorsements are append-only (ADR 0001). |
| Resolver | `src/policy_advisor/resolve/` | The wording version in force at the start of the term containing a date, with the endorsements that apply to that term. |
| Rules engine | `src/policy_advisor/rules/` | Waiting periods, credits across renewal, migration and portability, sub-limits, co-pay and proportionate deduction. Decides the outcome and the payable amount (ADR 0002). |
| API | `src/policy_advisor/api/` | FastAPI app factory, routes, bearer-token callers, RFC 9457 problem details, Idempotency-Key handling, JSON logs with request ids, liveness and readiness. |
| Extensions | `src/policy_advisor/api/extensions.py` | Later sections plug in here without editing core files: `advisor.api` (Section 3), `portability.api` (Section 4), `security.wiring` (Section 5). A module that does not exist yet is skipped, which is how an earlier section's lab workspace lacks a later feature. |
| Retrieval and advisor | `src/policy_advisor/retrieval/`, `src/policy_advisor/advisor/` | Clause-aware chunks with version and date payload; dense (fastembed `BAAI/bge-small-en-v1.5`), BM25 and reciprocal rank fusion; a local cross-encoder reranker; the version filter inside the query (ADR 0005, 0006). The answer model is OpenAI or Anthropic, chosen by `PA_LLM_PROVIDER` (`auto` prefers Anthropic, then OpenAI) with `PA_LLM_MODEL` to override the model; with no key, a deterministic offline answerer. |
| Security | `src/policy_advisor/security/`, `security/` | Entitlement guards, output validation, the advisor's tool allow-list, PII redaction for logs, audit records and traces, the injection variant set and the gitleaks configuration (ADR 0008). |
| MCP server | `src/policy_advisor/mcp_server.py`, `.mcp.json` | MCP Python SDK 1.x over stdio; every tool calls the HTTP API (ADR 0004). |
| Synthetic corpus | `corpus/` | `python -m corpus.generate --seed 7 --out corpus/out` (`make corpus`) writes insurers, plans, wordings, endorsements, 6 endorsements, 150 customers, 200 policies, 130 claims, 13 callers and the gold, holdout and version question sets to `corpus/out/`. |

## Request paths

**A coverage decision.** `POST /coverage/evaluate` with a claim. The middleware sets a request id and checks the Idempotency-Key. `get_caller` maps the bearer token to a synthetic caller; the policy guards check the caller may read that policy. The service loads the policy, resolves the clauses in force at the start of the term containing the admission date, runs the rules engine and stores an audit record: the claim without its personal fields, every clause used with its version and content hash, and the rule trace. The response carries the outcome, the payable amount and reasons that cite clause ids and versions.

**A replay.** `POST /audit/{decision_id}/replay` re-runs the stored claim against the clauses the record names and reports whether the decision matches and, if not, which clause changed.

**An advisor question.** `POST /advisor/ask` resolves the in-force version for the question's policy and date, retrieves with that version as a filter inside the query, and answers with citations. A money question goes to the rules engine; the model explains the engine's figure and never produces one. Output validation rejects citations that were not retrieved or not in force.

**An agent tool call.** Claude Code starts the MCP server over stdio from `.mcp.json`. The server calls the same HTTP API with a scoped token, so validation and entitlement apply to agents exactly as to any other caller.

## Running it

| Mode | Command | Clause store | Vector store |
|---|---|---|---|
| Local, no Docker | `make seed` then `make serve` | SQLite at `var/pa.db` | Qdrant local mode at `var/qdrant` |
| Compose | `make up` | Postgres 16 | Qdrant server |

The Compose API container migrates and seeds itself on start. Configuration comes from `PA_*` environment variables (`policy_advisor.settings`); `.env.example` lists them. Keys are optional; see the README.

## Quality gates

| Gate | Command | Where it runs |
|---|---|---|
| Lint, types | `make lint`, `make typecheck` | CI on every push |
| Spec-line coverage | `make spec` | CI |
| Contract | `make contract`; `make contract-diff` from Section 2 | CI |
| Unit, acceptance, property and contract tests | `make test`; the same suite on Postgres | CI, both databases |
| MCP, evals, security | `make mcp-test`, `make evals`, `make security` | CI |
| Mutation on changed modules | `make mutate-changed` | CI on pull requests (ADR 0007) |
| Secrets | gitleaks over the full history | CI |
| End to end | `make e2e` (CI uses `make e2e-compose`) | CI; the facilitator runs it at the wrap |
| Latency | `make perf`, `make perf-postgres` | Measured at the dry-run |

The scorecard (`make scorecard`) runs the rows each section contributes and prints them green or red; see `scorecard/README.md`.
