# policy-advisor-assist

The teaching repository for Day 1 of the acceler Agentic AI Engineering Program. Across five sections you build one service: a clause store and coverage decision service over synthetic health insurance wordings. It stores policy wordings as versioned clause trees, works out which clauses were in force for a policy on a date, decides whether a hospitalisation claim is covered and for how much, and cites every clause it used. Later sections add an MCP server for agents, retrieval with an advisor endpoint that answers with citations on a live OpenAI or Anthropic model, a review of an AI-written pull request, and security controls. The service is FastAPI with SQLAlchemy (SQLite or Postgres 16) and Qdrant. The `main` branch is the finished service; each folder under `sections/` holds that section's README, demos and lab starter files, and `scripts/workspace.py` builds them into runnable workspaces.

Who it is for:

- **Learners** work through the five sections in order, starting from [docs/prework.md](docs/prework.md) and [docs/learner_guide.md](docs/learner_guide.md).
- **Instructors** run the classroom day from [docs/facilitator_guide.md](docs/facilitator_guide.md) and [docs/runbook.md](docs/runbook.md).
- **Presenters** run the whole day as one demo from [docs/demo_guide.md](docs/demo_guide.md).

All data is synthetic. See [Data and safety](#data-and-safety).

## Contents

- [What is in Day 1](#what-is-in-day-1)
- [Quick start](#quick-start)
- [Keys and live models](#keys-and-live-models)
- [Run the service](#run-the-service)
- [Labs and demos](#labs-and-demos)
- [Quality gates](#quality-gates)
- [Make targets](#make-targets)
- [Architecture](#architecture)
- [Repository layout](#repository-layout)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)
- [Data and safety](#data-and-safety)

## What is in Day 1

Work through the sections in this order; it is the order of the day. Each section asks one question, breaks something on purpose with a demo, and has a lab with "done when" checks. Times are the section blocks in the facilitator guide's run of show (300 focused minutes, including a 10-minute opening and a 15-minute wrap).

| Section | The question it answers | Lab | Demos | Minutes |
|---|---|---|---|---|
| [1. Spec-driven development](sections/01-spec-driven-development/) | Can an agent build from this spec without guessing? | Review a flawed agent plan, write the as_of resolution spec slice (ticket T2), drive it through Claude Code in plan mode, and write the INV-3 property assertion | `flawed-plan`, `naive-deduction`, `mutable-store` | 60 |
| [2. CLAUDE.md, skills, hooks and MCP](sections/02-claude-md-skills-hooks-mcp/) | Which rules must the repository enforce, rather than ask for? | Read the guardrails, add the `search_clauses` tool and the `wording://` resource to the MCP server, register it in `.mcp.json`, debug the planted stdout fault, connect Claude Code and the Python client | `rule-without-hook` (live model), `mcp-stdout-log`, `weak-tool-description` (live model) | 45 |
| [3. RAG and vector databases](sections/03-rag-and-vector-databases/) | Did retrieval find the clause that was in force? | The Colab notebook `rag_lab.ipynb`: write `clause_aware_chunks`, `reciprocal_rank_fusion`, `version_filter` and `rerank_top_n`, then measure the pipeline on the gold, holdout and version question sets | `no-version-filter` | 80 |
| [4. AI-written code evaluation](sections/04-ai-written-code-evaluation/) | Do these AI-written tests catch a wrong rule? | Review the AI-written portability-credit pull request with the review checklist, measure its tests with mutation testing, compare with a separate read-only reviewer session, fill in the ledger | `add-portability-credit` | 50 |
| [5. Security and OWASP](sections/05-security-and-owasp/) | What can a document, a caller or a log leak or change? | Compare a prompt-only fix with the architectural controls on the injection set, write `entitlement_guard`, run the PII, secrets and supply-chain checks | `no-redaction`, plus `make injection-demo`, `make blocked-commit`, `make blocked-package` on the finished service | 40 |

Each section README has the demos with what to watch for, the lab steps, hints and a recap. The day ends with the wrap in [docs/learner_guide.md](docs/learner_guide.md#the-wrap): `make e2e` on the finished service and the scorecard.

## Quick start

You need Git, [uv](https://docs.astral.sh/uv/) and Python 3.12 (uv can install it). Docker is needed only for the Compose stack, gitleaks in Section 5, and mutation testing on a machine that is not Linux. Pick one of the three paths below.

### Windows laptop, no VM or WSL (PowerShell and uv)

GNU make is not available on plain Windows, so run the commands the Makefile would run, through `uv run --frozen`. The full Windows guide, with fixes for blocked launchers and ports, is [docs/local_setup_windows.md](docs/local_setup_windows.md).

```powershell
git clone https://github.com/ANI-IN/policy-advisor-assist.git
cd policy-advisor-assist
uv sync --frozen                                   # make install: .venv from uv.lock
Copy-Item .env.example .env                        # then set your keys in .env; it is git-ignored
uv run --no-project python scripts/precheck.py     # make precheck: one line per check

# make models: the embedding and reranker models into var/models, once (needs network)
uv run --frozen python -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; from policy_advisor.settings import Settings; s = Settings(); d = str(s.models_dir); TextEmbedding(s.embeddings_model, cache_dir=d); TextCrossEncoder(s.reranker_model, cache_dir=d); print('models ready in ' + d)"

# make seed: migrate SQLite and load the synthetic corpus
uv run --frozen python -m alembic upgrade head
uv run --frozen python -m policy_advisor.store.seed

# make serve: the API on http://127.0.0.1:8000, docs at /docs (Ctrl+C to stop)
uv run --frozen python -m uvicorn --factory policy_advisor.api.app:create_app --reload --reload-dir src --port 8000 --no-access-log
```

On plain Windows the precheck's `make` line fails; that line is expected, and the other checks still tell you whether the toolchain runs. Always start tools as Python modules (`python -m pytest`, `python -m uvicorn`) rather than the `.exe` launchers in `.venv`, which some endpoint policies block. Mutation testing (Section 4) needs Linux or Docker; without either, use the Colab runner described in the Section 4 README.

### Linux, macOS or WSL (with make)

```bash
git clone https://github.com/ANI-IN/policy-advisor-assist.git
cd policy-advisor-assist
make install         # .venv from uv.lock
cp .env.example .env # then set the keys you have; .env is git-ignored
make precheck        # checks this machine runs the toolchain, one line per check
make models          # embedding and reranker models into var/models, once
make seed            # migrate SQLite and load the synthetic corpus
make serve           # API on http://127.0.0.1:8000, docs at /docs
```

`make precheck` prints PASS, FAIL, WARN, SKIP or OPT per check with a `fix:` line under each failure, and ends `precheck: green` when nothing failed. On Windows, WSL 2 (Ubuntu) with `sudo apt install make` gives you this path. `make help` lists every target.

### Section 3 in Google Colab

Open the notebooks straight from GitHub:

- Learner notebook: [Open rag_lab.ipynb in Colab](https://colab.research.google.com/github/ANI-IN/policy-advisor-assist/blob/main/sections/03-rag-and-vector-databases/rag_lab.ipynb)
- Completed notebook: [Open rag_lab_completed.ipynb in Colab](https://colab.research.google.com/github/ANI-IN/policy-advisor-assist/blob/main/sections/03-rag-and-vector-databases/rag_lab_completed.ipynb)

Then:

1. File, then Save a copy in Drive, so the secrets and outputs belong to your copy.
2. Click the key icon (Secrets) in the left sidebar and choose **Add new secret** for each of these:

   | Secret | Needed |
   |---|---|
   | `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` | Yes, for the live answers and the faithfulness judge |
   | `PA_LLM_MODEL` | Only if setup 2 reports that your key cannot use the default model; use one of the models it lists |
   | `LANGSMITH_API_KEY` | For the step 2.4 trace in LangSmith |
   | `LANGSMITH_PROJECT` | Optional; the default project is `acceler-day1-rag-lab` |

3. Switch on **Notebook access** for each secret. The notebook reads them with `google.colab.userdata.get`. Never paste a key into a cell.
4. Run the setup cells. Setup 1 lists the keys it found and downloads the data bundle `rag_lab_bundle.zip` from the [`day1-v1` release](https://github.com/ANI-IN/policy-advisor-assist/releases/tag/day1-v1). Setup 2 makes one real call to the model and prints the provider, model and latency.

The bundle holds the synthetic corpus, both chunkings, cached embeddings and reranker scores, the gold, holdout and version question sets, and the `policy_advisor` package as a small wheel. Qdrant runs in memory inside the notebook. If no model key is found, setup 2 asks for one in a hidden prompt; skip it and the notebook still runs on the offline fallback, labels every answer `offline fallback`, and the judge shows "needs key". If Colab is blocked, open the same notebook locally in VS Code (or any Jupyter front end) with the repository's `.venv` as the kernel; it finds the repository and needs no bundle.

## Keys and live models

Every demo that involves a model calls a live provider: the advisor's answer on `POST /advisor/ask`, the faithfulness judge, the prompt-injection exercise, and Section 2's rule-against-hook and tool-description A/B runs. Embeddings and the reranker always run locally on CPU (fastembed, ONNX), with or without a key.

| Key or setting | What it powers |
|---|---|
| `ANTHROPIC_API_KEY` | The live answer model, judge and injection exercise (first choice under `PA_LLM_PROVIDER=auto`); Claude Code for `make mcp-dryrun` and the Section 2 live demos (or a Claude Code login) |
| `OPENAI_API_KEY` | The same, when no Anthropic key is set or with `PA_LLM_PROVIDER=openai`; optional OpenAI embeddings with `PA_EMBEDDINGS_PROVIDER=openai` |
| `LANGSMITH_API_KEY` | Uploading evaluation experiments, and the Section 3 notebook's trace |
| `LANGSMITH_PROJECT` | The LangSmith project for the notebook trace; default `acceler-day1-rag-lab` |
| `PA_LLM_PROVIDER` | `auto` (default): Anthropic if its key is set, else OpenAI if its key is set, else offline. Or `anthropic`, `openai`, `offline` |
| `PA_LLM_MODEL` | Overrides the chosen provider's model. Defaults: `claude-sonnet-5-5` (Anthropic) and `gpt-6.2-astra` (OpenAI) |
| `PA_LLM_TIMEOUT_SECONDS`, `PA_LLM_MAX_RETRIES` | Per-request timeout (default 60) and retries with exponential backoff (default 3) |

**A model the account cannot use.** If your account has no access to the default model, the provider answers 403 or 404 and `make live-check` reports FAIL with the error class (for example `PermissionDeniedError` or `NotFoundError`). Set `PA_LLM_MODEL` to a model the key can use, for example `gpt-6-luna` (the model in the verified runs in [docs/demo_guide.md](docs/demo_guide.md)), and run the check again. In Colab, setup 2 lists the models the key can use.

**The no-key fallback.** Without a key the service still runs: a deterministic extractive answerer replaces the answer model (with a one-line warning on stderr), the faithfulness judge shows "needs key", and `make injection` runs the 20-variant set against `SimulatedInstructionFollower`, a simulator whose rates are labelled as simulator results and never reported as live. Tests never call a provider: `tests/conftest.py` forces `PA_LLM_PROVIDER=offline`.

**Where keys go.** Copy `.env.example` to `.env` and set the keys there, or export them in your shell. `.env` is git-ignored and never committed, the Claude Code permissions and the `block_secret_reads.py` hook deny reading it, and gitleaks runs in CI. `scripts/workspace.py` never copies `.env` into a workspace; it passes the keys to the commands it starts. Keys are never logged: the `model call` log lines carry provider, model, latency and token counts only, and the same figures come back in the `model_calls` field of `/advisor/ask`.

Check the keys and the live path:

```bash
make live-check      # one tiny call per provider with a key: provider, model, latency, PASS or FAIL
make live-smoke      # 3 gold questions through /advisor/ask, the judge, the injection set live
```

Without make: `uv run --frozen python -m policy_advisor.advisor.live check` and `... live smoke`. With no key, `live-check` prints SKIP and exits 2, and `live-smoke` prints SKIP and exits 0. `live-smoke` writes `var/live/results.json` and `var/live/summary.md`.

**LangSmith tracing.** With `LANGSMITH_API_KEY` set, notebook step 2.4 sends a trace of the planted question to the project `acceler-day1-rag-lab` (or your `LANGSMITH_PROJECT`), reads it back, and prints its link. The root run `planted-question` is a chain with two children: `retrieve`, a retriever run that lists each chunk with its payload (insurer, plan, version, endorsement, effective dates, clause id), and `answer`, an LLM run that holds the model's reply with the input and output token counts the provider returned. EU workspaces also need `LANGSMITH_ENDPOINT`.

## Run the service

### Local mode (SQLite, no Docker)

`make seed` then `make serve` (Windows commands in [Quick start](#windows-laptop-no-vm-or-wsl-powershell-and-uv)). The clause store is SQLite at `var/pa.db` and Qdrant runs in local mode at `var/qdrant`. `make seed` is safe to repeat. To reset: delete `var/pa.db` and run `make seed` again.

### Docker Compose mode (Postgres 16 and Qdrant)

```bash
make models          # the API container reads the models from var/models, read-only
make up              # API, Postgres 16 and Qdrant; waits until healthy (docker compose up -d --build --wait)
make down            # stop; data volumes are kept
```

The API container migrates and seeds itself on start. `docker compose down -v` deletes the volumes for a full reset. Ports come from `PA_API_PORT`, `PA_POSTGRES_PORT` and `PA_QDRANT_PORT` (defaults 8000, 5432, 6333), bound to `127.0.0.1`.

### Health checks

```bash
curl -s 127.0.0.1:8000/healthz    # liveness: {"status":"ok"}
curl -s 127.0.0.1:8000/readyz     # readiness: {"status":"ready","checks":{...}}, 503 if a check fails
```

### An authenticated request

Every service endpoint except the health checks needs a bearer token from `corpus/out/callers.json`. All tokens there are synthetic. Advisors split the book: `advisor-01` holds P-2101 to P-2200 and `advisor-02` holds P-2201 to P-2300. The clauses in force for policy P-2207 on 1 June 2025, as `advisor-02`:

```bash
curl -s -H "Authorization: Bearer synthetic-adv02-225fa751c7d3fe39" \
  "127.0.0.1:8000/policies/P-2207/clauses?as_of=2025-06-01"
```

The answer names wording `ALD-BAS@v2`, term 2 and the endorsements applied. The same request with `advisor-01`'s token (`synthetic-adv01-2b0487011aaa9ede`) returns a 403 problem, because that advisor does not hold the policy. An advisor question, answered with citations:

```bash
curl -s -X POST 127.0.0.1:8000/advisor/ask \
  -H "Authorization: Bearer synthetic-adv02-225fa751c7d3fe39" -H "Content-Type: application/json" \
  -d '{"question": "What is the cataract limit?", "policy_id": "P-2207", "as_of": "2025-06-10"}'
```

In PowerShell, use `Invoke-RestMethod` with `-Headers @{ Authorization = "Bearer synthetic-adv02-225fa751c7d3fe39" }`. The interactive API docs are at `http://127.0.0.1:8000/docs`, and the published contract is [openapi/v1.yaml](openapi/v1.yaml). The endpoints are listed in [docs/resources.md](docs/resources.md#endpoints).

### The MCP server

The MCP server (`src/policy_advisor/mcp_server.py`, MCP Python SDK 1.x) runs over stdio and is not a Compose service. Its tools are `get_clauses_in_force`, `evaluate_coverage` and `search_clauses`, plus the resource `wording://{insurer}/{plan}/{version}`. Every tool calls the HTTP API at `PA_API_BASE_URL` (default `http://localhost:8000`) with the token of `PA_MCP_CALLER_ID` (default `advisor-01`), never the database, so start the API first.

| Goal | With make | Without make (PowerShell) |
|---|---|---|
| Claude Code | `.mcp.json` registers the server as `policy-advisor`; start `claude` in the repository and run `/mcp` | Same |
| Python client: list and call every tool | `make mcp-client` | `$env:PA_MCP_CALLER_ID = "advisor-01"; uv run --frozen python scripts/mcp_client.py` |
| Raw stdout, line by line, marked JSON-RPC or not | `make mcp-raw` | `... scripts/mcp_client.py --raw` |
| MCP contract tests | `make mcp-test` | `uv run --frozen python -m pytest tests/mcp -q -rs -p no:cacheprovider` |
| MCP inspector (needs Node) | `make mcp-inspect` | See `mk/mcp.mk` |

## Labs and demos

A lab or a demo runs in a workspace: a full copy of the repository in the state that section needs, written to `workspaces/` (git-ignored), with its own git history and a `start` tag, so `git diff start` shows what changed. `scripts/workspace.py` builds them from `main` and each `sections/*/state.toml`.

```bash
make sections                                  # every section, its lab and its demos
make lab SECTION=01                            # build workspaces/01-lab/
cd workspaces/01-lab && make install && make seed && make test
make demo SECTION=01 NAME=naive-deduction      # build workspaces/01-naive-deduction/ and run it
make workspaces-clean                          # delete every workspace
```

Without make (Windows), call the runner directly. `run` executes a command inside a workspace with the keys from the repository's `.env`:

```powershell
uv run --frozen python scripts/workspace.py list
uv run --frozen python scripts/workspace.py lab 01                     # add --force to rebuild and discard changes
uv run --frozen python scripts/workspace.py run 01-lab -- uv sync --frozen
uv run --frozen python scripts/workspace.py run 01-lab -- uv run --frozen python -m alembic upgrade head
uv run --frozen python scripts/workspace.py run 01-lab -- uv run --frozen python -m policy_advisor.store.seed
uv run --frozen python scripts/workspace.py demo 01 naive-deduction     # add --no-run to build only
uv run --frozen python scripts/workspace.py clean
```

Demos fail on purpose; a demo that passes is the problem. Each demo's `demo.toml` lists its commands and what to look for. A demo step that could not start (for example no Claude Code on PATH) ends the demo with `This demo did not run` and exit status 78.

| Section | Demo | What it shows |
|---|---|---|
| 01 | `flawed-plan` | An agent's plan, implemented step for step, breaks INV-3 |
| 01 | `mutable-store` | A store that updates wordings in place breaks the audit replay |
| 01 | `naive-deduction` | A proportionate deduction that also cuts exempt lines breaks INV-5 |
| 02 | `mcp-stdout-log` | One log line on stdout breaks the MCP stream |
| 02 | `rule-without-hook` (live model) | The same rule, written down and then enforced by a hook |
| 02 | `weak-tool-description` (live model) | Tool description A/B: does the agent pass the admission date |
| 03 | `no-version-filter` | Without the version filter, out-of-force wordings get cited |
| 04 | `add-portability-credit` | The pull request under review: green checks, wrong rule |
| 05 | `no-redaction` | Redaction after the model leaks personal data into the trace |

The two live Section 2 demos need Claude Code signed in on the machine (or `ANTHROPIC_API_KEY`). `add-portability-credit` runs mutmut, which needs Linux or Docker.

| Workspace | Starting state |
|---|---|
| `01-lab` | Resolver and rules engine are stubs; tests skip with reasons; the scorecard is red |
| `02-lab` | Clause store and decision service complete |
| `03-lab` | CLAUDE.md, hooks, permissions, MCP server and client; the four retrieval functions are stubs (the Colab notebook is the main lab) |
| `04-lab` | Retrieval and `/advisor/ask`, plus the portability-credit pull request as one commit on top of `start` |
| `05-lab` | Portability credit, without its entitlement check |
| `main` (the repository root) | The finished service with every security control |

If you fall behind, commit what you have in your workspace and build the next section's lab; it starts from the finished state of the section before.

## Quality gates

| Gate | With make | Without make (PowerShell) | What it checks |
|---|---|---|---|
| Tests | `make test` | `$env:HYPOTHESIS_PROFILE = "ci"; uv run --frozen python -m pytest` | Acceptance, property (Hypothesis, INV-1 to INV-5), contract, unit, MCP, retrieval, advisor, review, security and end-to-end tests on SQLite. `make test-fast` skips slow tests and stops at the first failure; `make test-postgres` runs the suite on Postgres 16 in Compose |
| Lint | `make lint` | `uv run --frozen python -m ruff check .` | ruff, line length 100 |
| Types | `make typecheck` | `uv run --frozen python -m pyright` | pyright in standard mode over `src`, `tests`, `corpus`, `specs` and `migrations` |
| Contract | `make contract` | `uv run --frozen python -m policy_advisor.api.openapi --check` | Fails if `openapi/v1.yaml` differs from the code |
| Contract diff | `make contract-diff` | `uv run --frozen python -m policy_advisor.mcp.contract_diff --engine auto` | v1 untouched, and `openapi/v2.yaml` against v1 for breaking changes (oasdiff in Docker, or a Python structural check) |
| Spec coverage | `make spec` | `uv run --frozen python specs/spec_coverage.py` | Lists acceptance criteria and invariants in `specs/spec.md` that no test claims with `@pytest.mark.spec` |
| End to end | `make e2e` | `uv run --frozen python scripts/e2e.py` | Eight stages on the running stack, or on uvicorn over SQLite: ingest, resolve, evaluate, advisor, MCP client, audit and replay, denials, latency. `make e2e-compose` runs it in Compose |
| Security | `make security` | Run each module: `uv run --frozen python -m policy_advisor.security.injection`, `.matrix`, `.pii_scan`, `.secrets_scan scan`, `.dependencies` | The injection variant set, the cross-customer matrix, the PII scan (Aadhaar-format and PAN-format values in audit records, logs, the trace export and outputs), gitleaks (Docker) and the dependency allow-list |
| Scorecard | `make scorecard` | `uv run --frozen python scripts/scorecard.py` | Runs every row in `scorecard/rows/` and prints it red or green, section by section; rows that need a key show `needs key` |

The scorecard runs each row's command with bash, so on Windows it needs Git Bash, and the rows whose command is a make target (Spec-line coverage, Contract, Mutation score, Security, End to end) need make; run the full scorecard in WSL or on Linux. Logs land in `var/scorecard/logs/`; see [scorecard/README.md](scorecard/README.md).

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs lint, typecheck, contract, spec and the contract diff; the tests on SQLite and on Postgres 16; each section's lab workspace; the MCP, evals and security targets; mutation testing on changed modules for pull requests (ADR 0007); `make e2e-compose`; gitleaks over the whole history; and the scorecard as a report.

## Make targets

`make help` lists every target. The Makefile includes `mk/*.mk`, so each section adds its own; a lab workspace has only the targets its section has reached. Each target's recipe in the [Makefile](Makefile) and `mk/*.mk` is the command to run without make.

| Target | What it does |
|---|---|
| `install` | Create `.venv` from `uv.lock` |
| `models` | Download the embedding and reranker models into `PA_MODELS_DIR` (default `var/models`) |
| `seed`, `migrate`, `corpus` | Migrate and load `corpus/out`; migrations only; regenerate the corpus |
| `serve` | API on SQLite with reload, port 8000 |
| `up`, `down` | Start and stop the Compose stack (API, Postgres 16, Qdrant) |
| `test`, `test-fast`, `test-postgres` | Every test on the fixed Hypothesis profile; the quick loop; every test on Postgres in Compose |
| `lint`, `typecheck`, `format`, `check` | ruff; pyright; ruff format and import sorting; everything CI runs for core |
| `spec` (`spec-coverage`) | Acceptance criteria and invariants that no test claims |
| `contract`, `contract-diff` | Fail if `openapi/v1.yaml` differs from the code; v2 against v1 breaking-change check |
| `precheck` | Environment check |
| `scorecard` | Run every scorecard row, section by section |
| `sections`, `lab`, `demo`, `workspaces-clean` | List the sections; build a lab workspace; build and run a demo; delete the workspaces |
| `e2e`, `e2e-compose` | End-to-end session on the running stack or SQLite; in Compose |
| `perf`, `perf-postgres` | p50 and p95 of evaluate and clauses, 500 requests each |
| `mcp-test`, `mcp-client`, `mcp-raw`, `mcp-server`, `mcp-inspect`, `hooks-test`, `mcp-dryrun` | Section 2: MCP contract tests; the Python client; raw stdout; the server in this terminal; the inspector; every Claude Code hook; the live rule-against-hook and description A/B runs |
| `evals`, `evals-gate`, `rag-test`, `bundle`, `notebooks` | Section 3: retrieval and answer evaluation; the release gates; retrieval and advisor tests; the Colab data bundle; regenerate the Section 3 notebooks |
| `mutate`, `mutate-changed`, `mutate-check`, `mutate-results`, `mutate-browse`, `review-coverage`, `reviewer` | Section 4: mutation testing on the rules and portability modules; on changed modules; the scorecard threshold; survivors; mutmut browse; line coverage of the portability package; the separate reviewer session |
| `security`, `injection`, `injection-demo`, `injection-live`, `xcustomer`, `pii-scan`, `gitleaks`, `deps-check`, `blocked-commit`, `blocked-package`, `security-hooks` | Section 5: every check; the injection set on the simulator; the planted document stage by stage; the set on the live model; the cross-customer matrix; the PII scan; gitleaks; the dependency allow-list; the two blocking demos; the gitleaks pre-commit hook |
| `live-check`, `live-smoke` | One tiny call per configured provider; the live end-to-end smoke run |

## Architecture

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
        GUARD[policy_guards<br/>entitlement, section 5]
        ROUTES[Core routes<br/>/wordings /policies<br/>/coverage/evaluate /audit]
        ADV["POST /advisor/ask<br/>section 3"]
        PORT["GET /policies/{id}/portability-credit<br/>section 4"]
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

In short: the resolver picks the wording version in force at the start of the policy term that contains the admission date; the rules engine decides the outcome and the payable amount; every decision is stored as an audit record that can be replayed. The advisor retrieves with the in-force version as a filter inside the vector query, sends money questions to the rules engine, and validates every citation. Later sections plug in through `src/policy_advisor/api/extensions.py` without editing core files. [docs/architecture.md](docs/architecture.md) has the components and the request paths.

| ADR | Section | Decision |
|---|---|---|
| [0001](docs/adr/0001-immutable-versioned-wordings.md) | 1 | Policy wordings are immutable versions with effective dates |
| [0002](docs/adr/0002-rules-engine-decides-money.md) | 1 | A deterministic rules engine decides coverage and money; the LLM only explains |
| [0003](docs/adr/0003-enforcement-over-guidance.md) | 2 | Rules that must hold are enforced by hooks, permissions and CI; CLAUDE.md is guidance |
| [0004](docs/adr/0004-mcp-server-calls-the-api.md) | 2 | Agents reach the service through an MCP server that calls the service's API, not the database |
| [0005](docs/adr/0005-version-prefilter-in-vector-query.md) | 3 | Version filtering happens inside the vector query, not on the top-k results |
| [0006](docs/adr/0006-reranker-only-if-worth-its-latency.md) | 3 | A reranker is used only if its quality gain is worth its latency |
| [0007](docs/adr/0007-mutation-testing-on-changed-modules.md) | 4 | Mutation testing runs in CI only on modules changed by a PR |
| [0008](docs/adr/0008-untrusted-llm-and-documents.md) | 5 | The LLM and every retrieved document are untrusted; controls sit in the architecture, not the prompt |

## Repository layout

| Path | What it holds |
|---|---|
| `sections/` | One folder per section: `README.md`, `demos/<name>/` (overlay files and `demo.toml`), `lab/` (starter files), `state.toml` (what the section adds), the Section 3 notebooks and the Section 4 Colab mutation runner |
| `scripts/` | `workspace.py` (lab and demo workspaces), `precheck.py`, `e2e.py`, `perf.py`, `scorecard.py`, `mcp_client.py` |
| `src/policy_advisor/` | The service: `domain/`, `store/`, `resolve/`, `rules/`, `api/`, `mcp_server.py` and `mcp/`, `retrieval/`, `advisor/`, `portability/`, `security/`, `settings.py`, `logging.py` |
| `tests/` | `acceptance/`, `properties/`, `contract/`, `unit/`, `mcp/`, `retrieval/`, `advisor/`, `review/`, `security/`, `e2e/` |
| `specs/` | The PRD, the spec with acceptance criteria and invariants, the template, worksheet and checklists, the flawed-plan drill, `spec_coverage.py` |
| `openapi/` | `v1.yaml`, the published contract (never edited by hand); `v2.yaml`, the next version |
| `corpus/` | The seeded synthetic corpus generator and its committed output in `corpus/out/` |
| `evals/` | Retrieval and answer evaluation, gates and thresholds, cached embeddings, the Colab bundle and notebook generator |
| `review/`, `mutation/` | The Section 4 review kit and the mutation testing runner |
| `security/` | Section 5 data: the injection variant set, thresholds, gitleaks config, dependency allow-list, the read-only role SQL, the OWASP mapping, the pre-commit hook |
| `scorecard/` | The scorecard rows and their rules |
| `migrations/`, `alembic.ini` | Alembic migrations |
| `Makefile`, `mk/` | Core targets, and one `.mk` file per area |
| `Dockerfile`, `docker-compose.yml` | The API image and the Compose stack (API, Postgres 16, Qdrant) |
| `.claude/`, `CLAUDE.md`, `.mcp.json` | Claude Code settings (permissions and hooks), hook scripts, the `/spec-slice` skill, project guidance, the MCP server registration |
| `.github/workflows/ci.yml` | CI |
| `docs/` | Pre-work, guides, runbook, architecture, resources and ADRs |
| `var/`, `workspaces/` | Local state (database, Qdrant, models, logs) and built workspaces; both git-ignored |

## Troubleshooting

The full table is in [docs/runbook.md](docs/runbook.md#recover-from-common-failures).

| Symptom | Likely cause | Fix |
|---|---|---|
| `Application Control policy has blocked this file` | An endpoint policy blocks programs in `.venv`, such as the `pytest.exe` and `uvicorn.exe` launchers | Run tools as modules, for example `uv run --frozen python -m pytest`. If Python itself is blocked, move to the lab VM or WSL 2. `make precheck` reports this as "test runners" or "new venv runs" |
| `make: command not found` | GNU make is not installed (plain Windows has none) | Use the `uv run --frozen ...` commands in this README, or install make in WSL 2 or on the lab VM (`sudo apt install make`) |
| `make precheck` says a port is in use | Another program, or an earlier `make serve`, holds 8000, 5432 or 6333 | Stop it (`make down`, or Ctrl+C in the other terminal), or set `PA_API_PORT`, `PA_POSTGRES_PORT` or `PA_QDRANT_PORT` in `.env` |
| Postgres tests or `make seed` hang, then pass | `localhost` tries IPv6 first on some machines | Use `127.0.0.1` instead of `localhost` in `PA_DATABASE_URL`, `PA_TEST_DATABASE_URL` and `PA_API_BASE_URL` |
| `make live-check` FAILs with a 403, a 404 or a model error | The account cannot use the default model | Set `PA_LLM_MODEL` to a model the account has (for example `gpt-6-luna`), then rerun |
| `POST /advisor/ask` returns 502 `model-provider-error` | The provider refused or failed the call; `detail` names the model and `provider_status` the provider's status | Same fix as the row above, then restart the service |
| `make live-check` prints SKIP and exits 2 | No `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` in the shell or `.env` | Set a key; the service keeps running on the offline answerer meanwhile |
| `make demo` ends with `This demo did not run` (exit 78) | A step could not start: no Claude Code on PATH, or no key and no `--use-claude-login` | Install Claude Code in this shell and run `claude` once to sign in, then rerun the demo |
| Every request returns 401 | No `Authorization: Bearer` header, or a token not in `corpus/out/callers.json` | Use a token from `callers.json` |
| The stdio MCP clients fail | Something writes to stdout in the server, or the API is not running | `make mcp-raw` labels each stdout line that is not JSON-RPC; move that logging to stderr. Start the API with `make serve` |
| Colab cannot open the notebook | Colab blocked on the network or the account | Open `sections/03-rag-and-vector-databases/rag_lab.ipynb` locally in VS Code (or any Jupyter front end) with the repository's `.venv` as the kernel |
| Colab setup 1 lists no keys | A secret is missing or **Notebook access** is off | Key icon, add the secret, switch on access, run setup 1 and 2 again |

## Documentation

| Document | For | What it covers |
|---|---|---|
| [docs/prework.md](docs/prework.md) | Learners | The environment check, the laptop route, the Colab check, Python for TypeScript engineers, and the self-check notebook [docs/prework_python_for_ts.ipynb](docs/prework_python_for_ts.ipynb) |
| [docs/local_setup_windows.md](docs/local_setup_windows.md) | Learners on Windows | Running the lab on a Windows laptop with PowerShell and uv, without a VM or WSL |
| [docs/learner_guide.md](docs/learner_guide.md) | Learners | How the day runs, lab workspaces, falling behind, the scorecard and the wrap |
| [docs/facilitator_guide.md](docs/facilitator_guide.md) | Instructors | Run of show, pre-day and dry-run checklists, section-by-section scripts and timing cues |
| [docs/demo_guide.md](docs/demo_guide.md) | Presenters | The whole day as one demo: what to open, what to run, what to say, and the verified output of each live call |
| [docs/runbook.md](docs/runbook.md) | Everyone | Start and stop, reset, re-seed, lab workspaces, keys, recovery from common failures |
| [docs/architecture.md](docs/architecture.md) | Everyone | Components, request paths, run modes and quality gates |
| [docs/resources.md](docs/resources.md) | Everyone | Sources behind the rules and the design, tool documentation, endpoints and settings |
| [docs/adr/](docs/adr/) | Everyone | The eight architecture decisions |
| [scorecard/README.md](scorecard/README.md) | Everyone | The scorecard rows and how they are judged |
| [review/README.md](review/README.md) | Section 4 | The review kit and its commands |
| [CLAUDE.md](CLAUDE.md) | Claude Code and contributors | How to work in this repository: map, commands, spec-first workflow, domain rules, guardrails |

Release [`day1-v1`](https://github.com/ANI-IN/policy-advisor-assist/releases/tag/day1-v1) ("Day 1 data bundles") has two assets:

- `rag_lab_bundle.zip`: the Section 3 Colab data bundle, which setup 1 of the notebook downloads (`make bundle` builds it).
- `portability-credit-pull-request.zip`: the Section 4 pull request, which the Colab mutation runner `sections/04-ai-written-code-evaluation/mutation_runner.ipynb` downloads.

## Data and safety

All data is synthetic. The insurers are Alder Health (synthetic) and Teak General (synthetic); every plan, policy, wording, customer, identifier and token is generated by `corpus/generate.py` with a fixed seed, and the Aadhaar-format and PAN-format strings belong to nobody. The repository contains no real insurer names, no real wording text and no personal data. This is a learning artifact built to production engineering standards; it is not approved for use with real customer data. Never commit a real key: `.env` is git-ignored and gitleaks scans every push.
