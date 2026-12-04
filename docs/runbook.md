# Runbook for the lab environment

How to start, reset and recover the service during the Day 1 lab. Every command runs from the repository root, or from the lab workspace you are working in, on the lab VM (Linux) or in WSL 2. All data is synthetic, so any of these steps can be repeated without risk to real data.

## Start and stop

| Goal | Command | Notes |
|---|---|---|
| Local API on SQLite | `make seed` then `make serve` | Serves `http://localhost:8000` with reload. Stop with Ctrl+C. Needs no Docker. |
| Full stack in Docker Compose | `make up` | API, Postgres 16 and Qdrant; waits until healthy. The API container migrates and seeds itself on start. |
| Stop the Compose stack | `make down` | Data volumes are kept. |
| Is it up? | `curl -s localhost:8000/readyz` | `{"status":"ready",...}` lists each readiness check. |
| End-to-end check | `make e2e` | Uses the stack that is already up, or starts uvicorn on SQLite on a free port and stops it afterwards. `make e2e-compose` starts and stops the Compose stack itself. |

The MCP server is not a Compose service. Claude Code and `scripts/mcp_client.py` start it over stdio when they need it, and it calls the API at `PA_API_BASE_URL` (default `http://localhost:8000`). Start the API first.

## Reset the database

SQLite (local mode):

```bash
rm -f var/pa.db
make seed
```

Postgres (Compose), which also clears the Qdrant collection:

```bash
docker compose down -v     # -v deletes the postgres-data and qdrant-data volumes
make up                    # the API container migrates and seeds again
```

Only the database is reset. The corpus in `corpus/out/` is committed and never changes during class.

## Re-seed

`make seed` runs the migrations and loads the corpus. It is safe to repeat: wordings are idempotent on their content hash, existing policies are skipped, and the replay-demo decision is stored once. Point it at Postgres with `PA_DATABASE_URL=postgresql+psycopg://pa:pa-local-only@127.0.0.1:5432/pa make seed`. Use `127.0.0.1` rather than `localhost` in host-side URLs: on some machines `localhost` tries IPv6 first and a database connection stalls for a long time before it falls back.

## Start a section from its lab workspace

Every section's lab runs in its own workspace: a full copy of the repository at the start of that section, with its own git history and a `start` tag. Build it from the repository root:

```bash
make lab SECTION=02                 # writes workspaces/02-lab/
cd workspaces/02-lab
make install                        # the workspace has its own .venv
make seed                           # migrations and corpus for this state
```

Your `.env` stays in the repository root and is never copied into a workspace. Commands started through `uv run --frozen python scripts/workspace.py run 02-lab -- <command>` read it from there; inside the workspace, export the keys you need in the shell or copy `.env.example` to `.env` yourself.

If you fall behind, keep what you have (`git add -A && git commit -m "wip"` inside the workspace) and build the next section's lab. `uv run --frozen python scripts/workspace.py lab NN --force` rebuilds a workspace from scratch and discards its changes.

If the Compose stack is running, rebuild it from the folder you are working in so the API image matches: `make down && make up`.

| Workspace | State |
|---|---|
| `01-lab` | Section 1 starts here. Resolver and rules engine are stubs; tests skip with reasons; `make scorecard` is all red. |
| `02-lab` | Clause store and decision service complete. |
| `03-lab` | CLAUDE.md, hooks, permissions, MCP server and client. The retrieval functions are stubs (the Colab notebook is the main lab). |
| `04-lab` | Retrieval and `/advisor/ask`, plus the portability credit pull request as one commit on top of `start`. |
| `05-lab` | Portability credit, without its entitlement check. |
| main (the repository root) | The finished service with every security control. |

Demos are built the same way, `make demo SECTION=01 NAME=naive-deduction`, into `workspaces/01-naive-deduction/`, and then run. `make sections` lists every lab and demo.

## Copy a learner's workspace to the facilitator VM

The wrap runs `make e2e` on the facilitator's copy of one learner's final Section 5 workspace. Pick the learner during the Section 5 debrief. The facilitator VM needs GNU make, uv, Docker and the models in `var/models`; run `make precheck` there before the day.

On the learner's VM:

```bash
cd workspaces/05-lab
git add -A && git commit -m "Section 5 final"   # skip if there is nothing to commit
git bundle create ~/learner-05.bundle main
```

Copy the file to the facilitator VM with whatever file transfer the VM provider gives you (for example `scp ~/learner-05.bundle facilitator-vm:~/`). Then on the facilitator VM:

```bash
git clone ~/learner-05.bundle learner-05 && cd learner-05
make install
make down && make up
make e2e
```

A bundle carries only commits, never `.env`, `var/` or the virtual environment, so the learner's keys stay on their VM. If no workspace is ready, run `make e2e` from the repository root, which is the finished service.

## Keys and the live models

Every demo that involves a model calls a live provider: the advisor's answer, the faithfulness judge, the injection exercise (`make injection-live`) and Section 2's rule-against-hook and tool-description A/B (`make mcp-dryrun`). Without a key the service still runs on the CI and no-key fallback: the offline answerer, local metrics only, and the `SimulatedInstructionFollower` for `make injection`. Embeddings and the reranker stay local (fastembed, ONNX on CPU) either way.

| Key | Used for | Where it goes |
|---|---|---|
| `ANTHROPIC_API_KEY` | The live answer model, judge and injection exercise (first choice under `PA_LLM_PROVIDER=auto`); Claude Code for `make mcp-dryrun` | `.env` on the VM (copied from `.env.example`) or exported in the shell; Colab Secrets for `rag_lab.ipynb` |
| `OPENAI_API_KEY` | The same, when no Anthropic key is set or with `PA_LLM_PROVIDER=openai` | Same |
| `LANGSMITH_API_KEY` | Uploading Section 3 experiments | Same |

`PA_LLM_PROVIDER=auto` (the default) picks Anthropic when its key is set, otherwise OpenAI, otherwise the offline answerer with a one-line warning on stderr. `PA_LLM_MODEL` overrides the model; `PA_LLM_TIMEOUT_SECONDS` (default 60) and `PA_LLM_MAX_RETRIES` (default 3, exponential backoff on 408, 409, 429, 5xx and connection errors) tune the calls. The rule-against-hook and tool-description A/B runs drive Claude Code itself, so they use Anthropic only and have no runner in the service.

Morning check, once the keys are in `.env` or the shell:

```bash
make live-check      # PASS or FAIL per provider with a key, with model and latency; exit 2 = no key
make live-smoke      # 3 gold questions through /advisor/ask, the judge, the injection set live
make injection-live  # the full injection set on the live model, per-turn JSON in var/live/
make e2e             # with a key, the advisor and the injection stage run on the live model
```

`make live-smoke` writes `var/live/results.json` and `var/live/summary.md`; every number in them is from that run. `LIVE_ARGS="--provider openai"` runs it against the other provider; `LIVE_ARGS="--variants V01,V05"` limits the injection set. A FAIL from `make live-check` names the error class (for example an authentication error or a model id the account cannot use); fix the key or set `PA_LLM_MODEL`.

The environment owner creates `.env` on each VM. `.env` is git-ignored, the Claude Code permissions deny reading it, and gitleaks runs in CI. Never paste a key into a notebook cell, a chat window or a slide. Keys are never logged; the `model call` log lines carry provider, model, latency and token counts only.

## Recover from common failures

| Symptom | Likely cause | Fix |
|---|---|---|
| `make precheck` says a port is in use | Another program, or an earlier `make serve`, holds 8000, 5432 or 6333 | Stop it (`make down`, or Ctrl+C in the other terminal), or set `PA_API_PORT`, `PA_POSTGRES_PORT` or `PA_QDRANT_PORT` in `.env`. |
| Tests or `make seed` against Postgres hang for a long time, then pass | `localhost` tries IPv6 first on some machines; `make precheck` shows it as a `localhost` WARN | Write `127.0.0.1` instead of `localhost` in `PA_DATABASE_URL`, `PA_TEST_DATABASE_URL` and `PA_API_BASE_URL`. |
| `make up` fails or Docker is not running | Docker engine stopped or unavailable | Start Docker. If it cannot run, use the local mode: `make seed && make serve` (SQLite and Qdrant local mode). |
| `Application Control policy has blocked this file` | Endpoint policy on a laptop blocks programs in `.venv`, such as the `pytest.exe` and `uvicorn.exe` launchers | Run tools as modules, for example `uv run --frozen python -m pytest`. If Python itself is blocked, move to the lab VM or WSL 2. `make precheck` reports this as "test runners" or "new venv runs". |
| `make: command not found` | GNU make is not installed (Windows has none) | On the lab VM or in WSL 2: `sudo apt install make`. On Windows without WSL, use the `uv run --frozen` commands in `docs/local_setup_windows.md`. The facilitator VM needs it for the wrap. |
| `uv sync` reports the lockfile is out of date | `pyproject.toml` was edited | `git checkout pyproject.toml uv.lock`, then `make install`. |
| Every request returns 401 | No `Authorization: Bearer` header, or a token not in `corpus/out/callers.json` | Use a token from `callers.json`; tests use `policy_advisor.api.testing.auth_headers`. |
| A customer or advisor gets 403 for a policy | Entitlement (from Section 5): the caller does not hold that policy | Expected. Advisors split the book: advisor-01 has P-2101 to P-2200, advisor-02 has P-2201 to P-2300. |
| `/policies/P-2207` returns 404 | The database is empty | `make seed`. |
| The stdio MCP clients fail (Claude Code, `make mcp-client`, the inspector) | Something writes to stdout in the server, or the API is not running | `make mcp-raw` prints each line the server writes to stdout and labels the ones that are not JSON-RPC; move that logging to stderr. Start the API with `make serve`. After changing `.mcp.json`, restart the Claude Code session. |
| MCP tools list but every call fails | The API is not at `PA_API_BASE_URL` | `make serve` in another terminal, or set `PA_API_BASE_URL`. |
| Models download during class, or `make models` is needed | `var/models` (or `PA_MODELS_DIR`) is empty on this VM | `make models` once (needs network); it downloads into `PA_MODELS_DIR`. The lab itself does not download. The Compose API mounts `var/models` read-only, so run `make models` before `make up`. |
| `make up` reports a port in use, or another clone's stack answers | `docker-compose.yml` names the project `policy-advisor-assist`, so two clones on one machine share one Compose stack and ports 8000, 5432 and 6333 | Run `make down` in the other clone first; run one stack per machine. |
| Postgres errors about missing tables or columns after moving to another workspace | The volume holds a schema from another state | `docker compose down -v && make up`. |
| `make e2e` fails | One stage failed; the stage line says which | Read the first FAIL line. A "SKIP" line is a feature this tree does not have yet, which is expected. Full results are in `var/e2e/result.json` and the API log in `var/e2e/server.log` (local mode). |
| `make e2e` fails only in the latency stage | The VM is busy or slow | Rerun once; `make perf` gives 500-request figures. The budgets are the design targets in `scripts/e2e.py` (p95 200 ms for evaluate, 50 ms for clauses); the dry-run may adjust them. |
| `make scorecard` row is red | See `scorecard/README.md` and the row's log in `var/scorecard/logs/` | A red row for a later section is expected. "needs key" means the row needs a key and was not run. |
| `make live-check` prints SKIP and exits 2 | No `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` in the shell or `.env` | Set a key. The service keeps running on the offline answerer meanwhile. |
| `make live-check` FAILs with a 403, a 404 or a model error | The account cannot use the default model | Set `PA_LLM_MODEL` to a model the account has, then rerun. |
| `POST /advisor/ask` returns 502 `model-provider-error` | The provider refused or failed the call; `detail` names the model and `provider_status` gives the provider's status | Same fix as the row above, then restart the service. |
| `make demo` ends with `This demo did not run` (exit 78) | A step could not start: no Claude Code on PATH, or no key and no `--use-claude-login` | Install Claude Code in this shell and run `claude` once to sign in, then rerun the demo. |
| Live calls fail with 429 | Rate limit on the provider account | The SDK retries with backoff (`PA_LLM_MAX_RETRIES`); for the smoke run, limit the injection set with `LIVE_ARGS="--variants V01,V05"`. |
| Colab cannot open the notebook | Colab blocked on the network or the account | Run the notebook locally: open `sections/03-rag-and-vector-databases/rag_lab.ipynb` in VS Code (or any Jupyter front end) with the repository's `.venv` as the kernel. It finds the repository and needs no bundle. |
