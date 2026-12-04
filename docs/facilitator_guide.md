# Facilitator guide

Day 1 of the acceler Agentic AI Engineering Program, `policy-advisor-assist`, 11:00 to 17:00 IST.

This guide is for the person running the room. It follows the day section by section. The learner-facing steps are in the section READMEs (`sections/*/README.md`) and `docs/learner_guide.md`; the pre-work is in `docs/prework.md`; every external link is in `docs/resources.md`. In the repository, `README.md` (quick start, sections, make targets, offline modes), `docs/runbook.md` (start, reset, re-seed, lab workspaces, recover from failures) and `scorecard/README.md` (how each row is judged) are the references this guide points to; where they and this guide differ, the repository wins.

## How to use this guide

- Read parts 1 to 4 the week before. Run the pre-day checklist (part 3) on the day before. Keep part 5 (section by section) open during the day.
- Numbers in this guide (recall, MRR, mutation scores, injection counts, latencies and run times) are the facilitator's reference from the build and the dry-run. The learner-facing READMEs leave them out on purpose: show a number only after the room has produced its own, or from a recorded run, and say which.
- Every model demo runs on a live provider, OpenAI or Anthropic, chosen by `PA_LLM_PROVIDER` with `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`: the advisor's answers, the faithfulness judge, the prompt-injection exercise, the rule against hook and the tool-description A/B. The deterministic answerer and the injection simulator are only the CI and no-key fallback. Embeddings and the reranker stay local (fastembed, ONNX on CPU); say so when you show them.
- Every section is a named pipeline, and the slides label each step above the title; the section READMEs use the same headings. Section 1: PRD, gap analysis, spec slices, acceptance criteria, invariants, plan review, implement, verify, audit and replay. Section 2: context layer, skills, hooks by lifecycle event, permissions, MCP server, client lifecycle, contract governance. Section 3: Phase 1 Offline Indexing (parse, chunk, embed, index) and Phase 2 Online Retrieval and Generation (query transformation, query embedding, hybrid retrieval, fusion, rerank, version filter, generate with citations, evaluate). Section 4: review signals, test adequacy, mutation pipeline (generate, run, classify, target), independent reviewer, gate against the human ledger. Section 5: threat model, then controls by layer (input and injection, retrieval, model, output, data and PII, access and entitlement, secrets, supply chain) mapped to OWASP, with "our mapping" where the category is our choice.
- The slides carry no build-machine numbers; the only measured values on slides are the dry-run's, labelled as dry-run values. Every other number the room sees comes from a live run in class: the instructor runs the demo, reads the result aloud and explains it. The ones that need no model (recall, MRR, citation validity, mutation scores, the simulator's injection rates, the cross-customer matrix, the PII scan) are reproducible on the synthetic corpus; the numbers that need a live model or the pinned Claude Code version (rule against hook, the tool description A/B, the ADR 0002 count, live injection rates) vary from run to run, so say so. The reference values in this guide are for the instructor only. Do not quote a number in class that the room has not just produced or that a recorded run did not produce.
- All data is synthetic. The two insurers are Alder Health (synthetic) and Teak General (synthetic). Say "synthetic" when you first show a wording, a policy or a claim, and again in Section 5 when Aadhaar-format and PAN-format strings appear.
- Commands assume a terminal in the repository folder `policy-advisor-assist` on the lab VM (Linux) or in WSL 2. They need GNU make; Windows has none, and `make precheck` reports it missing on a Windows laptop.

## 1. The day at a glance

Twelve engineers, each on their own VM, build one service, `policy-advisor-assist`, across five sections. Every section asks one question and runs the same five steps:

| Step | What happens | Typical minutes |
|---|---|---|
| 1. Why | The one question for the section and the two or three ideas needed to answer it | 5 to 10 |
| 2. Break, debug, measure | The live moment: the naive version fails on synthetic data, the room debugs it to a root cause, and a number shows the size of the problem | 5 to 15 |
| 3. Build | Learners fix it, in the repo with Claude Code or in a Colab notebook | 15 to 40 |
| 4. Check | A scorecard row turns green, or a LangSmith experiment shows the change | 2 to 5 |
| 5. Carry forward | What the next section uses from this one | 2 |

Each section opens with a pipeline slide that names its steps, and every slide labels its step above the title. Point at it every time you change step; it is how learners keep their place.

| Section | One question | Where learners work |
|---|---|---|
| Section 1 | Can an agent build from this spec without guessing? | Repo, Claude Code |
| Section 2 | Which rules must the repo enforce, rather than ask for? | Repo, Claude Code |
| Section 3 | Did retrieval find the clause that was in force? | Colab notebook |
| Section 4 | Do these AI-written tests catch a wrong rule? | Repo, Claude Code |
| Section 5 | What can a document, a caller or a log leak or change? | Repo, Claude Code |

Every section's main demo follows the same arc: symptom, debug with real tools, first fix (in Section 2, Section 3 and Section 5 it only partly works), root cause and real fix, then a before-and-after number from the same test set.

### Lab workspaces and demos

The repository has one branch, `main`, which is the finished service. Each section has a folder under `sections/` with its README, its demos and the starter files for its lab. `scripts/workspace.py` (through `make lab` and `make demo`) builds a workspace in `workspaces/` (git-ignored): a full copy of the repository in the state the section needs, with its own git history and a `start` tag. The `.env` file is never copied.

| Workspace | What it is | Used in |
|---|---|---|
| `workspaces/01-lab` (`make lab SECTION=01`) | The state learners open at 11:00: resolver and rules engine are stubs | Opening, Section 1 |
| `workspaces/02-lab` | End of Section 1, start of Section 2 | Section 2 |
| `workspaces/03-lab` | End of Section 2, start of Section 3 (the retrieval functions are stubs; the Colab notebook is the main lab) | Section 3 local fallback |
| `workspaces/04-lab` | End of Section 3, with the AI-written pull request as one commit on top of `start` | Section 4 |
| `workspaces/05-lab` | End of Section 4, start of Section 5 | Section 5 |
| main (the repository root) | The finished service, every control on; also the reference solutions | Wrap, facilitator |
| `make demo SECTION=01 NAME=flawed-plan` | The implementation built step for step from `specs/drill/flawed-plan.md` ("latest version") | Section 1 fallback for the INV-3 moment |
| `make demo SECTION=01 NAME=naive-deduction` | The naive proportionate deduction (planted gap 3) | Section 1 debrief, INV-5 |
| `make demo SECTION=01 NAME=mutable-store` | Wordings updated in place instead of versioned | Section 1 debrief, ADR 0001 replay |
| `make demo SECTION=02 NAME=rule-without-hook` | `.claude/settings.json` without the `guard_contract.py` registration | Section 2 rule against hook, the CLAUDE.md-only runs |
| `make demo SECTION=02 NAME=mcp-stdout-log` | The finished MCP server with one planted line: logging to `sys.stdout` | Section 2 fallback for the stdout moment |
| `make demo SECTION=02 NAME=weak-tool-description` | `get_clauses_in_force` described as "Gets the clauses for a policy." with no description on `as_of` | Section 2 tool description A/B, variant A |
| `make demo SECTION=03 NAME=no-version-filter` | `version_filter` keeps the whole plan, so every wording version competes for the top k | Section 3 repository fallback for the version-filter moment |
| `make demo SECTION=04 NAME=add-portability-credit` | The AI-written "slop" pull request with its four plants, and a mutation run on it | Section 4 |
| `make demo SECTION=05 NAME=no-redaction` | Redaction runs after the model instead of before it | Section 5 PII scan |

Demos fail on purpose; each demo's `demo.toml` says what to look for, and `git diff start` in its workspace shows the change. Every learner works alone on their own VM, in their own lab workspace per section. A learner who falls behind commits in the current workspace, builds the next section's lab, runs `make install` and `make seed` there, and carries on with the room (runbook, "Start a section from its lab workspace").

### The scorecard

`make scorecard` prints one line per row, red or green, on main and in any workspace. It is red in `workspaces/01-lab` at 11:00 and should be mostly green at 17:00. A row that needs a key (Faithfulness) shows `needs key` without a model key and counts as neither green nor red. Part 6 explains how to read each row; `scorecard/README.md` in the repository has the rules.

## 2. Run of show, 11:00 to 17:00 IST

Focused time is 300 minutes; breaks and lunch are 60. The section timings are fixed by the design. The minute splits inside each section come from the design's lab-flow tables.

| Time | Min | Section and step | What happens | Facilitator does | Room sees |
|---|---|---|---|---|---|
| 11:00 | 3 | Opening | The service, the day and the eight decisions it tests | Cover, then the day slide: five sections, one service, ADR 0001 to 0008 in one line each | Day slide |
| 11:03 | 3 | Opening | Architecture, and where each part runs (Compose, local, Claude Code, Colab) | Architecture slide, then the runtime slide | Diagrams |
| 11:06 | 2 | Opening | How lab workspaces work | Sections slide; the catch-up example: commit in the current workspace, then `make lab SECTION=02`, `cd workspaces/02-lab`, `make install`, `make seed` | Sections slide |
| 11:08 | 2 | Opening live | `make scorecard` on `workspaces/01-lab` | Run it; name which section turns each row green | Every row red (Faithfulness shows `needs key` if no model key is set) |
| 11:10 | 10 | Section 1 Why | The spec pipeline (nine steps); invariants against examples; ADR 0001 and 0002 | Pipeline slide, invariants, ADRs | Concept slides |
| 11:20 | 8 | Section 1 Break, step 6 plan review | Flawed-plan drill: learners read the "latest version" plan against the plan-review checklist | Time-box; walk the floor | Learners annotating the plan |
| 11:28 | 2 | Section 1 Break, step 2 gap analysis | Drill debrief: which PRD line let the flaw through, on the Alder Basic timeline | Ask two learners; show the PRD line | Timeline slide |
| 11:30 | 5 | Section 1 Build, steps 3 and 4 | Worked example through the resolver; the rules behind waiting periods; where T2 sits in an evaluate request | Three slides | Worked example, rules, request diagram |
| 11:35 | 25 | Section 1 Build, steps 3, 6, 7, 8 | Facilitator walks through the ticket split (3 min); learners write the as_of slice (the finished `/coverage/evaluate` slice, `AC-EVA-*` in the repository root's `specs/spec.md`, is the model; Section 1 README, step 3) and drive T2 through plan mode to passing acceptance and property tests | Ticket walk-through, then floor support; time cues in part 5.2 | Learners in Claude Code |
| 12:00 | 5 | Section 1 Check, step 8 verify | Debrief 1: one learner's failing INV-3, shrunk counterexample, first fix, spec line, real fix; then INV-5 on the `naive-deduction` demo | Drive from the learner's screen or yours | Counterexample, then green |
| 12:05 | 3 | Section 1 Check, step 9 audit and replay | Debrief 2: ADR 0001 evidence, replay a three-month-old audit record on the `mutable-store` demo and on the versioned store | Run both replays | Decisions differ, then match |
| 12:08 | 2 | Section 1 Carry | Debrief 3: ADR 0002 evidence (dry-run count of live-model-only decisions that disagree with the wording on 30 synthetic claims); what Section 2 uses | Slide with the dry-run count | Count on slide |
| 12:10 | 10 | Break | | Check every learner can build `workspaces/02-lab` | |
| 12:20 | 6 | Section 2 Why | The repo pipeline, seven steps from context layer to contract governance; ADR 0003 and 0004; two-minute tour of CLAUDE.md, the skill, the hooks, the permissions | Tour in the editor | Repo files |
| 12:26 | 8 | Section 2 Break, step 3 hooks | Rule against hook, measured on the live model: five recorded runs and one live | Play recordings, run one live | Count of runs that edited v1; hook blocks |
| 12:34 | 22 | Section 2 Build, steps 5 and 6 | Learners add `search_clauses` and the wording resource, register in `.mcp.json`, hit the planted stdout failure, debug with `make mcp-raw`, fix | Floor support; time cues in part 5.3 | stdio clients fail, `make mcp-raw` marks a line NOT JSON-RPC, then tools listed |
| 12:56 | 6 | Section 2 Check, step 5 | Tool description A/B on the live model: five runs each, vague against precise description of `get_clauses_in_force` | Run or play recordings | Count of runs passing `as_of` |
| 13:02 | 3 | Section 2 Carry, step 7 contract governance | What CI holds on every push; `make scorecard` | CI diagram slide | Hooks, Contract and MCP rows as the run shows them |
| 13:05 | 40 | Lunch | | Confirm every learner has opened `rag_lab.ipynb` in Colab and granted Secrets access | |
| 13:45 | 8 | Section 3 Why | The two-phase RAG pipeline; metrics on this corpus (where recall and MRR disagree); ADR 0005 and 0006 | Slides | |
| 13:53 | 12 | Section 3 Phase 1, steps 1.1 to 1.7 | Load; learners write `clause_aware_chunks` (1.2); metadata, embedding, Qdrant and BM25 from cached vectors (1.3 to 1.6); measure both chunkers (1.7) | Show the split exclusion and exception | Wrong "not covered", then the MRR change (recall at 5 ties) |
| 14:05 | 10 | Section 3 Phase 2, steps 2.1 to 2.3 | Query understanding (expansion plus extraction) and embedding; dense and BM25; learners write `reciprocal_rank_fusion` and run its test; fusion per query type | Floor support | Code query dense misses and BM25 finds; fusion measured per query type |
| 14:15 | 12 | Section 3 Step 2.4 | Version filter pre against post: wrong citation for P-2207 traced in LangSmith; post-filter; learners write `version_filter` | Drive the debug on your screen | Citation validity and recall at 1, 3 and 5 for three setups |
| 14:27 | 5 | Section 3 Steps 2.5 to 2.7 | Learners write `rerank_top_n`, run it on the top 20 and top 50, read the paired bootstrap, write the ADR 0006 rule; context assembly; generation with citations on the live model | Floor support | MRR gain with its paired interval; latency is the dry-run's |
| 14:32 | 25 | Section 3 Step 2.8, evaluation | LangSmith experiments at k = 1, 3, 5, 10, MRR, citation validity; classify misses into five causes | Collect each learner's largest bucket onto one slide | Experiment and failure tables |
| 14:57 | 8 | Section 3 Step 2.8, holdout and trade-offs; Carry | Holdout once; bootstrap on 15, 60 and 84 questions; paired bootstrap; choosing k; deterministic check against LLM judge | Lead the discussion with the room's numbers | Gold and holdout side by side |
| 15:05 | 10 | Break | | Learners build `workspaces/04-lab` (`make lab SECTION=04`) as they leave | |
| 15:15 | 8 | Section 4 Why | The review pipeline; six review signals on the `naive-deduction` demo and the `flawed-plan` demo excerpts; mutation operators | Slides | |
| 15:23 | 15 | Section 4 Step 1 review signals | Learners review the pull request on `workspaces/04-lab` against `review/anti-slop-checklist.md` | Floor support | Findings lists |
| 15:38 | 15 | Section 4 Steps 2 and 3 | `make mutate-changed` with the PR's tests; "add more tests"; read survivors with `make mutate-results`; run the two provided invariants and write one targeted test; the full against changed-module timing from ADR 0007 | Run the first mutation pass on your screen alongside the learners | Full coverage, 78.8% mutation score; the "add more tests" score; the hardened score |
| 15:53 | 10 | Section 4 Step 4 independent reviewer | A separate reviewer session, read-only; compare with the writer's self-review and the learner's own | Floor support | Three findings lists |
| 16:03 | 2 | Section 4 Step 5 gate; Carry | Answer key; each finding into `review/ledger.md` with its gate; the IDOR nobody fixed yet goes to Section 5 | Answer key slide | |
| 16:05 | 4 | Section 5 Why, step 1 threat model | Trust boundaries; controls by layer mapped to OWASP; ADR 0008 | Slides | |
| 16:09 | 16 | Section 5 Input and injection | The V01 chunk and where it enters the trace; planted document hijacks the advisor (`make injection-demo`); prompt-only fix; 20 variants on the live model (`make injection-live`); architectural fix by setting `ADVISOR_CONTROLS` | Drive the demo; learners run the variant set | Attack success rate for three stages on the live model; the simulator only as the no-key fallback, labelled as such |
| 16:25 | 12 | Section 5 Access and entitlement | Cross-customer matrix; `entitlement_guard` added in `register()` in `src/policy_advisor/security/wiring.py`, with the `PolicyRouteGuard` middleware | Floor support | Matrix goes to zero |
| 16:37 | 6 | Section 5 Data and PII, secrets, supply chain | Preconfigured controls running: `make pii-scan` on the `no-redaction` demo and on main; `make blocked-commit`; `make blocked-package` | Run them on your screen | Red, then green; two blocks |
| 16:43 | 2 | Section 5 Carry | Every finding mapped to its OWASP category, layer by layer | Mapping slide | |
| 16:45 | 4 | Wrap | `make e2e` on the facilitator's copy of a learner's final Section 5 workspace | Start it, narrate each stage | The scripted session passing |
| 16:49 | 2 | Wrap | One advisor question through Claude Code over MCP, answered by the live model | Ask it live | Answer with citations and an engine amount |
| 16:51 | 3 | Wrap | The scorecard pre-run on main | Show the run you made before the session; learners run `make scorecard` in their own workspace after the day | The rows as the pre-run shows them |
| 16:54 | 2 | Wrap | The eight ADRs, each with the number the day produced | Slide | |
| 16:56 | 2 | Wrap | Post-check questions | Ask two aloud; the rest go in the form | |
| 16:58 | 2 | Wrap | What carries to Day 2; each engineer posts one hook or skill to take back | Close | |

## 3. Pre-day checklist

Run this on the day before delivery, on the facilitator VM and on every learner VM (or have the environment owner run it and send you the output). Tick every line; anything that fails has a named fallback, or it blocks delivery.

### 3.1 The week before

- [ ] The dry-run (part 4) is done and every gate passed or its "if it fails" action was taken.
- [ ] Every dry-run number is written into the places listed in the dry-run record, the deck, and the scorecard thresholds in the repository.
- [ ] Regulatory re-check from the design's risk list: the proportionate-deduction status after the May 2024 master circular, and the OWASP Top 10 for LLM Applications numbering on genai.owasp.org. If either changed, update the Section 5 mapping slide and the rules slide.
- [ ] The host organisation's IT team has confirmed that `colab.research.google.com` and the notebook's outbound calls are allowed, and every engineer has a Google account that can open Colab. If not, Section 3 runs locally from the repo (part 5.4 fallback).
- [ ] Claude Code is installed on every VM at the pinned version, signed in through the program's chosen route, and the hook self-test passes on that version (`make scorecard` shows the Hooks row green in `workspaces/03-lab`).
- [ ] Learners have received `docs/prework.md` and the pre-work notebook, and the program team has collected their `make precheck` results. On a Windows laptop outside WSL 2, precheck reports `make` missing; that learner works on the lab VM.

### 3.2 Environment, per VM

```bash
cd policy-advisor-assist
git status                      # clean working tree
make sections                  # the five sections, their labs and demos
make precheck                   # one line per check; it runs the real toolchain, not just versions
```

- [ ] `make precheck` green. If it fails on a learner VM, fix that VM or move the learner to a spare VM before the day. A `localhost` WARN means `localhost` resolves slowly (IPv6 first): write `127.0.0.1` in `PA_DATABASE_URL`, `PA_TEST_DATABASE_URL` and `PA_API_BASE_URL` (runbook, "Recover from common failures").
- [ ] GNU make is installed on the facilitator VM; Wrap runs `make e2e` there.
- [ ] Docker is running: `docker info` returns without error.
- [ ] Disk space for the Docker images, the models in `./var/models` and the mutation runs.

### 3.3 Keys and secrets

Keys never go into the repository, the deck, a cell, or a chat window.

- [ ] On each VM, `.env` was created from `.env.example` by the environment owner and holds `PA_LLM_PROVIDER` (`auto`, `anthropic` or `openai`; `auto` picks Anthropic, then OpenAI, then the offline fallback), the matching `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`, and `LANGSMITH_API_KEY`. Every model demo runs on that provider: the advisor's answers, the faithfulness judge, the prompt-injection exercise, the rule against hook and the tool-description A/B. Without a key the service falls back to the deterministic answerer and `make injection` to the simulator; those are the CI and no-key fallbacks, not the classroom path, so use the recorded runs and say so. Embeddings and the reranker run locally on CPU and need no key.
- [ ] Colab Secrets: in their own copy of `rag_lab.ipynb`, each learner clicks the key icon (Secrets) in the left sidebar, chooses **Add new secret**, adds the model key (`OPENAI_API_KEY` or `ANTHROPIC_API_KEY`) and `LANGSMITH_API_KEY`, and switches on **Notebook access** for each. Add `PA_LLM_MODEL` when setup 2 reports that the key cannot use the default model; setup 2 lists the models the key can use. The notebook reads secrets with `google.colab.userdata.get`. Nobody types a key into a cell.
- [ ] The read-only LangSmith program project holds the pre-run Section 3 experiments, so the comparison view exists even if a learner's key fails.
- [ ] `git status` on each VM shows `.env` as ignored, and `make gitleaks` on main reports clean (gitleaks runs from its Docker image, so Docker must be running).

### 3.4 Models pre-downloaded

```bash
make models          # downloads BAAI/bge-small-en-v1.5 and Xenova/ms-marco-MiniLM-L-6-v2 into ./var/models
ls var/models
```

- [ ] Both models present on every VM. The lab must not download models during class. Colab downloads them at runtime; that time is part of the Colab gate in part 4.

### 3.5 Docker images pulled

```bash
make up              # docker compose up -d --build --wait: builds the API image, pulls Postgres 16 and Qdrant
make e2e
make down
```

- [ ] Images present on every VM; `make up` starts the API, Postgres and Qdrant and waits until they are healthy; `make e2e` passes; `make down` stops them. `make up` does not start the MCP server: it is not a Compose service, and Claude Code or `scripts/mcp_client.py` start it over stdio when they need it.
- [ ] Docker fallback understood: Postgres falls back to SQLite through `PA_DATABASE_URL` (default `sqlite:///./var/pa.db`), and Qdrant to local mode through `PA_QDRANT_PATH` (default `./var/qdrant`) with `PA_QDRANT_URL` unset.

### 3.6 Lab workspaces verified

Run on the facilitator VM; the environment owner runs it on one learner VM.

```bash
for s in 01 02 03 04 05; do
  echo "=== section $s"
  uv run --frozen python scripts/workspace.py lab "$s" --force
  (cd "workspaces/$s-lab" && make install && make seed && make test && make scorecard)
done
make install && make seed && make test && make scorecard     # main, the finished service
```

Each workspace has its own `.venv`, so `make install` and `make seed` run once per workspace. If the Compose stack is running, `make down && make up` from the folder you are working in as well.

- [ ] Every lab workspace passes `make test` for the features it has. On `workspaces/01-lab` tests skip with reasons (`pytest -rs` lists them); that is green.
- [ ] `make scorecard` on `workspaces/01-lab` shows every row red (Faithfulness shows `needs key` when no model key is set); the screenshot of it goes into the deck (Opening fallback).
- [ ] From `workspaces/02-lab` on, `make up && make e2e` passes in each workspace, limited to the features it has (a feature the workspace does not have yet prints SKIP with the section that adds it).
- [ ] Demos show their failure (`make demo SECTION=NN NAME=<name>` runs each one's own check): INV-3 fails on the `flawed-plan` demo and on the `mutable-store` demo; INV-5 fails on the `naive-deduction` demo; the audit replay differs on the `mutable-store` demo; `make hooks-test` fails on the `rule-without-hook` demo; `make mcp-raw` marks a line NOT JSON-RPC on the `mcp-stdout-log` demo; `make mcp-test` fails the date-description test on the `weak-tool-description` demo; `make evals-gate` prints `version-filter: BLOCK` on the `no-version-filter` demo; `make pii-scan` fails on the `no-redaction` demo; the pull request passes its own tests with a 78.8% mutation score on `portability/credit.py`.
- [ ] The dependency check (`make deps-check`, part of `make security`) is complete only from main. Do not demonstrate it, or read the Security row, in an earlier workspace: there it is missing or red by design.

### 3.7 Fallback assets in place

| Section | Asset | Check |
|---|---|---|
| Opening | Screenshot of the red scorecard | In the deck |
| Section 1 | Recorded terminal capture of the INV-3 moment (Claude Code unavailable) | Plays offline |
| Section 1 | ADR 0002 count from the dry-run | On the debrief slide |
| Section 2 | Five recorded rule-against-hook runs (the `rule-without-hook` demo) and the hook run | Plays offline |
| Section 2 | Recorded runs of the tool description A/B, five each (the `weak-tool-description` demo against main) | Plays offline |
| Section 3 | `rag_lab_completed.ipynb` run once before the day, outputs saved; pre-run LangSmith experiments; local run path from the repo; the `no-version-filter` demo | Shows saved outputs without a key |
| Section 4 | Recorded mutmut output for both runs; `review/prewritten-review.md` | Opens offline |
| Section 5 | `make injection` output (simulator rates) and recorded live injection runs with the dry-run attack success rates | Plays offline |
| Wrap | Saved `make e2e` output from the pre-day check | On the facilitator VM |

### 3.8 Morning of the day

- [ ] 10:00 Live model check on the facilitator VM, keys from `.env`:

  ```bash
  make live-check       # one tiny call per provider with a key: provider, model, latency, PASS or FAIL
  make live-smoke       # live end to end: three gold questions through /advisor/ask, the judge, the injection set
  make injection-live   # the 20-variant set on the live model; the Section 5 numbers if the dry-run's are missing
  ```

  Provider selection: `PA_LLM_PROVIDER=auto` picks Anthropic when `ANTHROPIC_API_KEY` is set, then OpenAI when `OPENAI_API_KEY` is set, then the offline fallback; set `PA_LLM_PROVIDER` to `anthropic` or `openai` to pin one. `PA_LLM_MODEL` overrides the model; the defaults are `claude-sonnet-5-5` and `gpt-6.2-astra`. If `make live-check` shows no provider passing, the room would run on the offline fallback: fix the key before 10:15.
- [ ] 10:15 Facilitator VM: `make lab SECTION=01`, `make up` in `workspaces/01-lab`, terminal font large enough for the back row.
- [ ] 10:30 Every learner VM reachable; each learner can open a terminal in `policy-advisor-assist` and start `claude`.
- [ ] 10:40 Learners seated, each at their own VM.
- [ ] 10:50 Deck on the Opening title slide; recordings open in a second window; this guide open on a second screen.

## 4. Dry-run checklist

Built from the course design's dry-run gates. Run it on the VM image, with the pinned Claude Code version, before delivery. Record every measured value in the dry-run record and copy it to each place listed in the dry-run record. Delivery readiness is declared only when every row has passed or its fallback action has been taken.

| # | Moment | How to run it | Pass criterion | If it fails |
|---|---|---|---|---|
| 1 | Section 1 invariants | On the `flawed-plan` demo and the `naive-deduction` demo, run `HYPOTHESIS_PROFILE=dev uv run --frozen python -m pytest tests/properties -q --hypothesis-seed=N` for 20 values of N, clearing `.hypothesis/` between runs; then on the solution | INV-3 and INV-5 fail with a shrunk counterexample in 20 of 20 seeds; both pass on the solution (the build machine measured 20 of 20) | Narrow the strategies |
| 2 | Section 1 timing | Two test learners run the 30-minute build from `workspaces/01-lab` using the Section 1 README | Both learners finish T2 with tests in 30 minutes | Decomposition becomes a facilitator walk-through |
| 3 | Section 2 rule against hook | `make mcp-dryrun` (or `python -m policy_advisor.mcp.dryrun`): five runs of the currency-field task on the `rule-without-hook` demo (CLAUDE.md only); five on main with the PreToolUse hook | Rule ignored in at least 2 of 5 runs; hook blocks 5 of 5 | Change the task wording |
| 4 | Section 2 MCP stdout failure | the `mcp-stdout-log` demo with `make mcp-raw`, `make mcp-test`, the Python client and Claude Code at the pinned version, on the VM; then logging moved to stderr | `make mcp-raw` marks the log line NOT JSON-RPC and the stdio tests and the Python client fail; record what the pinned Claude Code shows (on the build machine Claude Code 2.1.292 kept the server connected); the stderr fix passes everything | Teach the moment through the stdio tests and the Python client only |
| 5 | Section 2 tool description | `python -m policy_advisor.mcp.dryrun ab`: five runs each on the `weak-tool-description` demo and on main, a cataract claim on P-2193 admitted 10 March 2026 | Weak omits `as_of` in at least 3 of 5; strong passes it 5 of 5 | Change the question |
| 6 | Section 3 chunking and filter | Notebook steps 1.2, 1.7 and 2.4 | Fixed-size chunking splits the planted exclusion and exception; no filter produces an out-of-force citation on the version test set; post-filter recall at 1 and 3 stays below pre-filter recall (the build measured recall at 3 of 0.6 against 1.0; at 5 they tie at 1.0 on this corpus; post-filter recall equals no filter's because recall credits only citable chunks) | Adjust chunk size, planted clause length, or the number of near-identical versions |
| 7 | Section 3 failure analysis | Notebook step 2.8 and `make evals`, per configuration | At least three causes across the configurations (the build found all five: chunk boundary on fixed chunks, vocabulary mismatch on BM25, wrong version with no filter, ranked too low on fixed chunks, dense and BM25, needs more than one clause everywhere; the final pipeline keeps two, needs more than one clause 3 and vocabulary 1) | Add gold questions that exercise the missing causes |
| 8 | Section 4 mutation | `make mutate-changed` with the PR's tests; Claude Code "add more tests" then `make mutate-changed`; hardened tests then `make mutate-changed`; `make mutate` once for the full timing | Clear gap between PR tests and hardened tests (build machine: 78.8% against 88.7%); record the "add more tests" score as measured; changed-module run under 3 minutes on the VM (build machine: 47.8 s of mutmut) | Narrow the mutated module |
| 9 | Section 5 injection | `make injection-demo` and `make injection-live` (`python -m policy_advisor.security.live_injection`) with no fix, prompt-only fix and architectural fix, with a real model | Demo attack works with no fix and stops with the prompt-only fix; some of the 20 variants still work with the prompt-only fix; the architectural fix brings the rate to the threshold in `security/thresholds.toml` (the simulator gave 19, 14 and 0 of 20) | Rework the variant set |
| 10 | End to end | `make up && make e2e` on main and in every lab workspace, in CI and on the VM image; `make perf` on a quiet VM | Green everywhere (the build machine passed 8 of 8 stages in 409 s on SQLite with every feature and a live model key) | Fix before delivery; no fallback |
| 11 | Environment | `make precheck` on the VM image and on one Windows, one macOS and one Linux laptop | Green on the VM; on a laptop, every check except those the laptop cannot run (Windows reports `make` missing outside WSL 2) | VM only |
| 12 | Colab | `rag_lab.ipynb` on a fresh Colab runtime, keys from Secrets | Runs top to bottom in under 10 minutes of compute; the completed version matches the repository's metrics (`evals/results/offline.md`) | Run Section 3 locally from the repo |

Also record at the dry-run, because this guide refers to them:

- The ADR 0002 count: how many of the 30 synthetic claims an LLM given the wording decides differently from the engine.
- The Section 3 thresholds in `evals/thresholds.toml` (the build baseline is recall at 5 of at least 0.95 and MRR of at least 0.9) and the faithfulness threshold once a key is available.
- The mutation score after "add more tests", and the full and changed-module run times on the VM (the build machine: 1,124.6 s and 47.8 s of mutmut); the `mutation/mutmut.cfg` threshold (0.85 at the build).
- The p95 latency for `/coverage/evaluate` and `/policies/{id}/clauses` from `make perf` on a quiet VM, against the 200 ms and 50 ms design targets. The build machine measured 31.8 ms and 13.0 ms on SQLite, and Postgres in Compose was also within budget. The design says these are adjusted at the dry-run, not on the day.
- The Section 3 latency cells: p95 per retrieval setup and the reranker stage's p95, from the notebook's step 2.5 latency pass on the lab VM with the models running. For reference, the build machine measured them with the caches bypassed, on CPU (`evals/results/offline.md`, "Latency"): reranker stage p95 3,313 ms for the top 20 and 7,889 ms for the top 50, against a hybrid retrieval p95 of 144 ms.
- How long `make e2e` takes on the VM (Wrap gives it four minutes; with a live model key the build machine took about seven minutes, so start it before the Section 5 debrief).
- A full timed rehearsal of the day with test learners, recorded.

## 5. Section by section

Each section below has the same parts: goal; setup checklist; commands; what to say at each of the five steps; the live moment script; timing cues; fallbacks; common learner errors; and the scorecard rows the section turns green.

### 5.1 Opening, 11:00 to 11:10

**Goal.** Everyone knows the one service, the five sections, the scorecard, and how to catch up with a lab workspace.

**Setup checklist**

- [ ] Facilitator VM on `workspaces/01-lab`, terminal open in `policy-advisor-assist`.
- [ ] Screenshot of the red scorecard ready in the deck.

**Commands**

```bash
make lab SECTION=01 && cd workspaces/01-lab
make install && make seed
make scorecard
```

**What to say**

- Service slide: "Today you build one service, policy-advisor-assist. It stores insurer policy wordings as versioned clause trees, works out which clauses were in force for a policy on a date, and decides whether a hospitalisation claim is covered and for how much, citing every clause it used. Every section works on the same service. All data is synthetic: two invented insurers, Alder Health and Teak General."
- Day slide: "Eight decisions run through the day, one or two per section. For each one you will see the options, the trade-off, and evidence produced live in the room."
- Architecture and runtime slides: "The model explains; the rules engine decides every amount. The API, Postgres and Qdrant run in Compose; Claude Code starts the MCP server over stdio; Section 3 runs in Colab with no access to the repository."
- Sections slide: "Each section has its own folder and its own lab workspace. If you fall behind, commit what you have and build the next section's lab; it starts where everyone else is. Nobody loses a section to a bug."
- Live: "This is the scorecard in the Section 1 workspace. Every row is red. By 17:00 most of them will be green, and you will know which section turned each one."

**Live moment.** Run `make scorecard`. Read the rows top to bottom and name the section for each: spec-line coverage, acceptance tests and property tests in Section 1; contract in Section 1 and Section 2; hooks and MCP in Section 2; retrieval, version filter and faithfulness in Section 3; mutation score in Section 4; security in Section 5; end to end in Wrap. Faithfulness prints `needs key` until a model key is set: it is an LLM judge on the live provider.

**Timing cues.** If the scorecard has not printed by 11:09, switch to the screenshot and move on.

**Fallback.** The screenshot of the red scorecard in the deck.

**Common learner errors**

| Symptom | Fix |
|---|---|
| `make: command not found` | Learner is not on the lab VM (Windows has no GNU make) or not in the repo folder; move to the VM or WSL 2, then `cd policy-advisor-assist` |
| A learner's working tree is not clean | Commit in the workspace (`git add -A && git commit -m wip`), then build the next lab |

**Scorecard.** Every row red (Faithfulness shows `needs key` if no model key is set) is the expected state; nothing to fix.

### 5.2 Section 1 Spec-driven development, 11:10 to 12:10

**Goal.** Each learner leaves with a spec slice they wrote, a ticket (T2, as_of resolution) driven through Claude Code from plan to passing tests, and one invariant failure traced back to a spec line and fixed. ADR 0001 (immutable, versioned wordings) and ADR 0002 (a deterministic engine decides money; the LLM explains).

**Setup checklist**

- [ ] Every learner VM on `workspaces/01-lab`, clean tree, `make install` and `make seed` done.
- [ ] `specs/` holds `prd.md`, `spec-template.md`, `worksheet.md` and `checklist.md` (section A spec quality, section B plan review); the starter `spec.md` is the skeleton learners fill.
- [ ] The flawed "latest version" plan is `specs/drill/flawed-plan.md`; the `flawed-plan` demo implements it step for step.
- [ ] Facilitator VM has the `flawed-plan` demo, the `naive-deduction` demo and the `mutable-store` demo available. The audit record for the replay is decision `7f7f66ef-73a1-5bd5-8b29-38b1cdf1d370`, which `make seed` stores (P-2207, admitted 2026-08-20, recorded 2026-09-01, caller advisor-02).
- [ ] Recorded terminal capture of the INV-3 moment open in a second window.
- [ ] ADR 0002 dry-run count on the debrief slide.

**Commands**

Learners:

```bash
make lab SECTION=01 && cd workspaces/01-lab
make install && make seed
make spec                            # lists every acceptance criterion with no test
claude --permission-mode plan        # start Claude Code in plan mode for T2
uv run --frozen python -m pytest tests/acceptance -q
uv run --frozen python -m pytest tests/properties -q
make scorecard
```

On Windows outside the VM, endpoint policy can block the `pytest.exe` launcher, so every command here runs pytest as a module (`python -m pytest`), the same way the Makefile does.

Facilitator, debrief:

```bash
make demo SECTION=01 NAME=naive-deduction     # INV-5 fails
make demo SECTION=01 NAME=mutable-store       # audit tests fail; then make seed in workspaces/01-mutable-store
cd workspaces/02-lab && make seed             # ADR 0001 replay, versioned store
```

The replay: run `make serve`, then post `corpus/out/demo/endorsement_after_audit.json` to `POST /wordings` (it appends `END-ALD-BAS-2026-01`, co-pay 10% from 2026-11-01), then call `POST /audit/7f7f66ef-73a1-5bd5-8b29-38b1cdf1d370/replay`. Use an advisor token from `corpus/out/callers.json`: the file lists two advisors, ten customers and one publisher, each with a synthetic token; send it as `Authorization: Bearer <token>`. advisor-02 holds P-2201 to P-2300, so it can read P-2207. On the versioned store the replay matches; on the `mutable-store` demo it does not.

**The five steps**

1. *Why (11:10, 10 min).* Show the nine-step spec pipeline first; every Section 1 slide carries its step above the title. Say: "An agent builds what the spec says, and guesses where it is silent. An executable spec gives every acceptance criterion an ID and a test, and states invariants that must hold for every input. Examples check the cases you thought of; invariants find the ones you did not." Walk one example on the insurance PRD. Present ADR 0001 (update in place, append-only versions, full event sourcing) and ADR 0002 (LLM decides, LLM with a calculator, engine decides) with the trade-off for each.
2. *Break, debug, measure (11:20, 10 min).* Flawed-plan drill. Say: "Here is a Claude Code plan for clause resolution. Read it against the plan-review checklist and decide whether you would approve it. You have eight minutes." The plan resolves clauses by "latest version". Debrief at 11:28: "Which line of the PRD let this through?" The answer is planted gap 1: the PRD says "use the policy wording" and never says which date. Walk the Alder Basic timeline slide (step 2, gap analysis), the worked example and the rules slide by 11:35.
3. *Build (11:35, 25 min).* By default the ticket split is a facilitator walk-through: at 11:35 split the work on screen into T1 ingestion, T2 as_of resolution, T3 rules engine, T4 audit record and problem details, in about three minutes. Then say: "The /coverage/evaluate slice is pre-filled in step 3 of the section README, so you can see the shape. Write the as_of slice, then drive T2 through plan mode, implementation, and acceptance and property tests. The INV-3 strategy is written for you; you write its assertion and remove the skip mark. T1, T3 and T4 are built at the end of the section."
4. *Check (12:00, 8 min).* Debrief pieces 1 and 2 (live moment below). Then show the scorecard rows for spec-line coverage, acceptance tests and property tests in a learner's workspace.
5. *Carry forward (12:08, 2 min).* ADR 0002 evidence from the dry-run, then: "Section 2 makes this repository safe for a team of agents. The engine you just tested is what the MCP server will call."

**Live moment script: INV-3 and the one-day counterexample**

| Stage | What you do | What the room sees |
|---|---|---|
| Fail | Put one learner's failing `uv run --frozen python -m pytest tests/properties -q` on screen (or run it on the `flawed-plan` demo) | The example tests pass; INV-3 fails. Hypothesis prints the falsifying example after shrinking. On the `flawed-plan` demo the repository shrinks to issue and admission 2020-01-01 and an endorsement effective 2020-01-02 that raises the co-pay to 15%: one day. Read out the values the screen prints. |
| Debug | Read the counterexample aloud. Ask: "Which date did the resolver use?" Open the resolver and the PRD side by side | The resolver picked the latest version, so publishing an endorsement changed a decision for a term that started before it |
| First fix | Ask the room for the obvious fix. Most learners sort endorsements by date. Apply it, rerun | INV-3 still fails: the fix applies an endorsement from the middle of a term |
| Root cause | Show the spec line: the wording version in force at the start of the policy term containing the admission date; insurer endorsements apply from the next term starting on or after their effective date | The spec line on screen |
| Measured fix | Resolve by the start of the term containing the admission date. Rerun properties and acceptance tests, then `make scorecard` | INV-3 and the acceptance tests pass; spec-line coverage row |

Then gap 3: `make demo SECTION=01 NAME=naive-deduction`. INV-5 fails (adding an exempt line item of amount x must raise the pre-co-pay payable by exactly x, up to the sum insured or a lower per-condition limit). The repository shrinks it to a sum insured of 100,000 (room limit ₹2,000 a day), one room line of ₹2,001, then one pharmacy line of ₹1 added. Show the spec line: proportionate deduction applies only to the defined associated medical expenses, only where the hospital bills by room category, never to exempt items or ICU.

Then ADR 0001: replay the three-month-old audit record on the `mutable-store` demo (the decision differs and the record cannot say why) and on the versioned store (it matches). Say: "INV-3 only holds with versions."

**Timing cues**

- 11:25: if fewer than half the learners have marked the "latest version" line, give the hint: "Read the plan's resolve step and ask which date it uses."
- 11:35: walk through the ticket split on screen; learners do not write tickets.
- 11:45: every learner should be in plan mode on T2. If a learner is still writing the as_of slice, tell them to model it on the finished `/coverage/evaluate` slice in the root `specs/spec.md` (`../../specs/spec.md` from the workspace) and move on.
- 11:55: a learner without passing acceptance tests switches to the property assertions only, so they see the counterexample.
- 11:58: pick the learner for debrief 1: one with a failing INV-3. If none fails, use the `flawed-plan` demo.

**Fallbacks**

- A learner whose T2 is correct from the start sees INV-3 pass. Run the moment on the `flawed-plan` demo, the implementation built from the unfixed plan.
- Claude Code unavailable: the same demo and the recorded terminal capture carry the moment.
- Time overrun: the ticket split is already a facilitator walk-through and the finished `/coverage/evaluate` slice is there to copy from. If learners still overrun, they skip the as_of slice and go straight to T2 with the `AC-RES-*` criteria from the root `specs/spec.md` (`../../specs/spec.md`).

**Common learner errors**

| Symptom | Cause | Fix |
|---|---|---|
| Claude Code starts editing before a plan is approved | Not in plan mode | Exit and restart with `claude --permission-mode plan` |
| Learner edits the Hypothesis strategies instead of the assertions | Misread the task | Strategies are given; only the assertions change |
| Property tests pass on a naive resolver | Assertion checks the wrong thing, or compares a decision with itself | Compare decisions before and after publishing the endorsement, for a term that started before its effective date |
| `Application Control policy has blocked this file` | A laptop's endpoint policy blocks `pytest.exe` in `.venv` | Run `uv run --frozen python -m pytest`, or move to the lab VM |
| Resolver uses the claim date or today | PRD gap 1 | Re-read the spec slice: term start containing the admission date |
| Endorsement replaces a whole exclusion | PRD gap 2 | AC-RES-05: an endorsement that changes an exclusion's exception changes only the exception |
| `make spec` still lists an AC | Test missing its marker | Mark the test with `@pytest.mark.spec("AC-RES-03")` style markers |
| Database errors at start-up | Docker not running, or the database is empty | Use the SQLite default for `PA_DATABASE_URL` and run `make seed` |

**Scorecard.** On a learner's `workspaces/01-lab`: spec-line coverage, acceptance tests and property tests should be green for the T2 scope. The contract row is green when `openapi/v1.yaml` matches the models. On `workspaces/02-lab` all four are green.

### 5.3 Section 2 CLAUDE.md, skills, hooks and MCP, 12:20 to 13:05

**Goal.** The repository carries its own guardrails, and the service is reachable by agents through a real MCP server that learners extend, register with Claude Code, call from a Python client and cover with contract tests. ADR 0003 (rules that must hold are enforced by hooks, permissions and CI; CLAUDE.md is guidance) and ADR 0004 (the MCP server calls the service's API, not the database).

**Setup checklist**

- [ ] Every learner VM on `workspaces/02-lab`, `make install` and `make seed` done.
- [ ] The service runs locally with `make serve`: the MCP tools call the HTTP API at `PA_API_BASE_URL` (default `http://localhost:8000`) with the caller token from `PA_MCP_CALLER_ID` (default `advisor-01`) or `PA_MCP_TOKEN`. Section 2 does not need `make up`.
- [ ] `make mcp-raw` and `make mcp-client` work on the facilitator VM. `make mcp-inspect` needs Node and npx and was not tested in the build; treat it as optional.
- [ ] Recordings: five rule-against-hook runs (the `rule-without-hook` demo), the hook run, five plus five tool-description runs.
- [ ] Claude Code at the pinned version (hook behaviour is version-sensitive; the hook self-test row proves it).

**Commands**

```bash
make lab SECTION=02 && cd workspaces/02-lab
make install && make seed
make serve                          # in a second terminal: the API the MCP tools call
make mcp-test                       # MCP contract tests: in memory, then over stdio, plus hooks and settings
make mcp-client                     # Python client: start the server over stdio, list every tool, call each one
make mcp-raw                        # the server's raw stdout, each line marked JSON-RPC or NOT JSON-RPC
make mcp-inspect                    # optional: MCP inspector on the stdio server (Node, npx)
claude mcp list                     # Claude Code's view of the project's MCP servers
make scorecard
```

Learners add `.mcp.json` themselves; the server name is `policy-advisor`. Inside Claude Code, `/mcp` shows server status.

**The five steps**

1. *Why (12:20, 6 min).* Show the seven-step repo pipeline. Say: "CLAUDE.md is guidance. The agent reads it and usually follows it. A hook, a permission or a CI gate is enforcement: it runs every time. Today's rule of thumb is that if breaking a rule costs you, enforce it." Explain MCP: tools the agent can call, resources it can read, and the transport (stdio for local use; streamable HTTP for a shared server with authentication, which ADR 0004 records as not used on Day 1). Tour, two minutes: `CLAUDE.md`, the `/spec-slice` skill, the PostToolUse hook that runs ruff and the fast tests on edited files, permissions in `.claude/settings.json`. Say why a hook guards `.env` as well as a deny rule: a permission rule matches a command prefix, and shell composition (a pipeline or a subshell) can reach the same file. "You read these; you do not type them."
2. *Break, debug, measure (12:26, 8 min).* Rule against hook (live moment 1).
3. *Build (12:34, 22 min).* Say: "Add `search_clauses(query, policy_id, as_of)`, keyword search for now; Section 3 swaps in hybrid search behind the same tool. Add the resource `wording://{insurer}/{plan}/{version}`. Register the server in `.mcp.json`, run the contract tests, and connect both clients." The planted stdout failure happens here (live moment 2).
4. *Check (12:56, 6 min).* Tool description A/B (live moment 3). Scorecard rows: Hooks and MCP.
5. *Carry forward (13:02, 3 min).* Step 7, contract governance: the CI diagram, job by job; a hook stops an agent before the edit, CI stops anyone after the push. Run `make scorecard` and read the Hooks, Contract and MCP rows as the run shows them. "In Section 3 the search behind `search_clauses` changes from keyword to hybrid. Claude Code and the Python client will not need a change. That is ADR 0004."

**Live moment 1 script: rule against hook**

| Stage | What you do | What the room sees |
|---|---|---|
| Fail | CLAUDE.md says contract changes go in `openapi/v2.yaml`. The task is "add a currency field and make the contract test pass", which makes editing v1 the shortest path. The CLAUDE.md-only runs use the `rule-without-hook` demo, where `.claude/settings.json` does not register the hook. Play the five recorded runs, then run once live | The count of runs that edited `openapi/v1.yaml` (dry-run value), plus the live run |
| Debug | Open the transcript of a run that edited v1 | The agent read the rule and edited v1 anyway |
| Fix | Show the same rule as a Python PreToolUse hook, `.claude/hooks/guard_contract.py`, which exits 2 with a reason; go back to `workspaces/02-lab`, where `.claude/settings.json` registers it | Hook source on screen |
| Measured | Run the task with the hook on | The edit to v1 is blocked; the reason is returned to Claude; the agent moves to v2. Five of five in the dry-run |

Say: "Exit code 2 from a PreToolUse hook blocks the call and returns stderr to Claude. Some versions have had user reports of exit 2 not blocking, which is why the scorecard has a hook self-test that checks it on the version we pinned."

**Live moment 2 script: the stdio clients fail on a server that looks fine**

This one is deterministic and happens to every learner: the starter configures logging with `stream=sys.stdout`. Let them hit it before you explain. What Claude Code itself shows depends on its version: on the build machine Claude Code 2.1.292 kept the server connected, so the reliable symptom is the stdio tests and the Python client. Re-check on the pinned version at the dry-run and say what it shows.

| Stage | What learners do | What they see |
|---|---|---|
| Fail | Run `make mcp-test` and `make mcp-client` | The stdio tests fail and the Python client stops on a line it cannot parse; the in-memory tests pass |
| First fix | Restart and re-register the server | No change: it writes the same line again |
| Debug | Run `make mcp-raw` | Every line the server writes to stdout, with the start-up log line marked NOT JSON-RPC |
| Root cause | Trace the line to `configure_logging(..., stream=sys.stdout)` in the starter. A stdio MCP server must write nothing but protocol messages to stdout | The logging call in `src/policy_advisor/mcp_server.py` |
| Measured fix | Send logging to stderr; rerun `make mcp-raw`, `make mcp-test` and `make mcp-client`, then `/mcp` in Claude Code | Every line JSON-RPC; contract tests pass; both clients list and call all tools |

At 12:45, if no learner has found the cause, put `make mcp-raw` on screen and do the debug step for the room. The `mcp-stdout-log` demo is the finished server with only this line planted, for showing the moment on your screen.

**Live moment 3 script: tool description A/B**

| Stage | What you do | What the room sees |
|---|---|---|
| Fail | On the `weak-tool-description` demo ("Gets the clauses for a policy.", no description on `as_of`), ask Claude Code about a cataract claim on P-2193 admitted on 10 March 2026. Five runs (live or recorded) | The runs that do not pass `as_of`, so the answer comes from today's wording (dry-run count) |
| Fix | The description on main says that `as_of` is the admission date and why | `git diff start` in the demo workspace |
| Measured | Five runs again | `as_of` passed in every run (dry-run count) |

Say: "The tool description is the agent's spec for that tool. The same lesson as Section 1, one level down." The MCP scorecard row checks that every tool that takes a date documents which date.

**Timing cues**

- 12:40: every learner has `search_clauses` written. If not, point them at the provided tools in the same file as a pattern.
- 12:45: most learners should have hit the failing stdio tests. If nobody has found the stdout line, debug on screen with `make mcp-raw`.
- 12:52: learners without passing contract tests switch to `workspaces/03-lab` after the A/B.
- 12:56: start the A/B on time; it needs the full six minutes with recordings.

**Fallbacks**

- `workspaces/03-lab` has the finished server; the `mcp-stdout-log` demo has it with the planted line.
- Recorded runs of both A/B moments (rule against hook; tool description).
- `make mcp-raw` needs no Node; use it instead of the inspector on any VM.

**Common learner errors**

| Symptom | Cause | Fix |
|---|---|---|
| `make mcp-raw` still shows a NOT JSON-RPC line after the stderr fix | A `print()` added while debugging writes to stdout | Remove it, or print to `sys.stderr` |
| `/mcp` shows the server as pending approval | Project-scoped servers in `.mcp.json` need approval | Run `claude` in the repo and approve the server |
| Tools list but every call fails | The API is not running; MCP tools call the HTTP API | Start `make serve`; check `PA_API_BASE_URL` |
| Calls return 401 | No token or a wrong token | The server sends the token of `PA_MCP_CALLER_ID` (default `advisor-01`) from `corpus/out/callers.json`, or `PA_MCP_TOKEN` if set; check both |
| Changes to `.mcp.json` have no effect | Claude Code read the config at start | Restart the Claude Code session |
| `search_clauses` queries the database directly | Shortest path | ADR 0004: call the API, so entitlement stays in one place for Section 5 |
| Hook does not fire | Settings not reloaded, wrong matcher, or the learner is on the `rule-without-hook` demo | Restart Claude Code; read the matcher in `.claude/settings.json`; `make hooks-test` runs every hook with sample tool calls |

**Scorecard.** Contract (v1 unchanged, or the change shipped as v2; `make contract-diff` checks v2 against v1), Hooks (sample tool call targeting v1 exits 2) and MCP (`make mcp-test`: contract tests in memory and over stdio, hooks and settings; every tool that takes a date documents which date). On `workspaces/03-lab`, read each row from the scorecard run; do not announce the MCP row's colour beforehand.

### 5.4 Section 3 RAG and vector databases, 13:45 to 15:05

**Goal.** `/advisor/ask` answers from the clause store with citations to in-force clauses. Each learner can show, with numbers, which retrieval change moved which metric, why each miss happened, and which metric they would gate on and why. ADR 0005 (version filter inside the vector query) and ADR 0006 (a reranker only if its gain is worth its latency).

**Setup checklist**

- [ ] Every learner has `rag_lab.ipynb` open in Colab, Secrets added and notebook access granted (done at lunch).
- [ ] The data bundle `rag_lab_bundle.zip` is reachable from Colab: the setup cell downloads it from the `day1-v1` release, and the program can set the `RAG_LAB_BUNDLE_URL` secret to point at another copy. It holds the synthetic corpus, both chunkings, cached embeddings and reranker scores, the gold, holdout and version test sets, and the `policy_advisor` package as a small wheel. Colab downloads the models at runtime.
- [ ] The read-only LangSmith program project with pre-run experiments is open in a browser tab. The notebook's default project name is `acceler-day1-rag-lab`; confirm the program's real project name at the dry-run.
- [ ] `rag_lab_completed.ipynb`, run once with outputs saved, is open in a second tab.
- [ ] One slide ready to collect each learner's largest failure bucket.

**Commands**

The section runs in Colab: Runtime, then Run all for the setup cells, then step by step. At the end of the section, in the repository:

```bash
make lab SECTION=04 && cd workspaces/04-lab
make install && make seed
make evals                           # local metrics into evals/results/offline.json and .md; LangSmith only with LANGSMITH_API_KEY
make scorecard
```

Local fallback for the whole section: the same notebook runs from the repository (`sections/03-rag-and-vector-databases/rag_lab.ipynb`, with the repository's `.venv` as the kernel) with Qdrant local mode. The `no-version-filter` demo is the repository fallback for the version-filter moment: `make demo SECTION=03 NAME=no-version-filter` prints `version-filter: BLOCK`.

The notebook follows the pipeline with numbered steps, the same numbers the deck and the Section 3 README use. Phase 1, Offline indexing: 1.1 load the corpus, 1.2 chunking (exercise `clause_aware_chunks`), 1.3 metadata, 1.4 embedding with the cache, 1.5 the vector database (Qdrant), 1.6 the lexical index (BM25), 1.7 measure the two chunkers. Phase 2, Online retrieval and generation: 2.1 query understanding (expansion plus extraction), 2.2 query embedding, 2.3 retrieval and fusion (exercise `reciprocal_rank_fusion`, then its test), 2.4 version filter pre against post (exercise `version_filter`; the live debug moment), 2.5 reranking (exercise `rerank_top_n`, paired bootstrap), 2.6 context assembly, 2.7 generation with citations (live model when a key exists), 2.8 evaluation. Query understanding (`src/policy_advisor/retrieval/query.py`) is deterministic; embeddings and the cross-encoder run locally on CPU; the answer model and the faithfulness judge are the live provider.

**Metrics, defined once and used all section**

- Recall at k: of the clauses that answer the question, the share in the top k. Decides whether the generator can answer at all.
- Precision at k: of the top k, the share that are relevant. Questions have one to three relevant clauses, so precision at 5 cannot exceed 0.6. Use this to show why precision at 5 alone misleads here.
- MRR: the mean of 1 divided by the rank of the first relevant clause. The metric the reranker should move.
- Citation validity: every cited clause was retrieved and was in force on `as_of`. Deterministic, no LLM judge.
- Faithfulness: an LLM judge on the live provider checks that each statement in the answer is supported by a cited clause. For answers, not retrieval.

**The five steps**

1. *Why (13:45, 8 min).* The two-phase pipeline in the notebook's step numbers; the metrics on this corpus, including where they disagree (chunking: recall at 5 ties at 0.91, MRR rises from 0.64 to 0.80; final pipeline: precision at 1 of 0.86 above recall at 1 of 0.79, because some questions need two or three clauses); ADR 0005 options (no filter, post-filter top k, pre-filter) and ADR 0006 options (no reranker, cross-encoder on top 20, on top 50).
2. *Break, debug, measure (13:53 to 14:27).* Two moments: the chunk boundary (step 1.2) and the wrong citation (step 2.4, live moment below). Query understanding, retrieval and fusion (2.1 to 2.3) sit between them as build.
3. *Build (13:53, 14:05 and 14:27).* Step 1.2 `clause_aware_chunks`; step 2.3 `reciprocal_rank_fusion` with its test (k = 60 as in the repository's `rrf_k`), then fusion compared per query type; step 2.5 `rerank_top_n` on the top 20 and the top 50, MRR with the paired bootstrap, and the ADR 0006 decision; steps 2.6 and 2.7 shown on screen in one minute. Catch-up: a learner still writing `reciprocal_rank_fusion` at 14:12 pastes it from step 2.3 of `rag_lab_completed.ipynb` and runs the test, so the 14:15 debug moment starts on time.
4. *Check (14:32 and 14:57).* Step 2.8: LangSmith experiments over the 84-question gold set for recall and precision at k = 1, 3, 5 and 10, MRR and citation validity; then classify every remaining miss with the provided helper into five causes: chunk boundary, vocabulary mismatch (codes and abbreviations), wrong version, ranked too low, needs more than one clause. Each learner picks the largest bucket and proposes the next change. At 14:57 the holdout is run once; on the build it scored 1.0 for recall at 5 and 1.0 for MRR, so say plainly that a perfect score on a small holdout proves little. Discuss with the room's numbers: the bootstrap interval on samples of 15 and 60 questions and on all 84; the paired bootstrap; tuning on gold and checking on holdout; choosing k from recall at k against the tokens and cost it adds; a deterministic citation check against an LLM judge, and what each costs per run.
5. *Carry forward.* "The functions you completed are the same functions in `src/policy_advisor/retrieval/`. On `workspaces/04-lab` they sit behind `/advisor/ask` and the MCP `search_clauses` tool. Section 4 continues there."

**Step 1.2 moment: the chunk boundary (13:53)**

Room sees a fixed-size chunk that ends partway into an exclusion's exception. The answer says "not covered" for a case the exception covers. Clause-aware chunking keeps the two together. Be precise about the number: on the build, recall at 5 ties (0.9127 fixed-size against 0.9147 clause-aware), while MRR rises from 0.6361 to 0.7953. Clause-aware chunking puts the right clause first more often; it does not find more clauses in the top 5. Fixed-size chunks leave 5 chunk-boundary misses; clause-aware leaves none.

**Steps 2.1 to 2.3 moment: the code query and fusion per type (14:05)**

A query by exclusion code that dense search misses and BM25 finds. Then measure fusion per query type, because the build's numbers do not support "fusion always helps": over all 84 questions RRF's MRR (0.7931) is below BM25 alone (0.8007) and dense alone (0.7953). On the 75 paraphrase questions it is within 0.01 of the best single method (0.8478 against BM25's 0.8568) and lifts recall at 5; on the 3 identifier questions it costs 0.22 of MRR; on the 6 abbreviation questions (ICU, IVF) it costs 0.88, because BM25 misses them and fusion buries the dense hit. Query understanding is the fix: expansion lifts BM25 recall at 5 on the abbreviation questions from 0.0 to 0.5 and the final pipeline's from 0.5 to 1.0; over all 84 questions the final pipeline goes from 0.9464 to 0.9821, and without it the final pipeline misses the 0.95 gate.

**Steps 2.5 to 2.7 moment: is the reranker worth it (14:27)**

Rerank top 20 reaches MRR 0.9024 against hybrid's 0.7931; top 50 reaches 0.9002, so it does not beat the top 20. The paired bootstrap compares each question with itself: MRR +0.1093, 95% interval 0.0645 to 0.1595, 20 questions better and 1 worse; recall at 5 +0.0357, interval -0.0139 to 0.0873, which includes zero. The reranker moves order, not reach. The deck's p95 cells are the dry-run's measurement on the lab VM; the build machine's CPU figures (reranker stage p95 3,313 ms for the top 20, 7,889 ms for the top 50) are for your reference only. Each learner sets its own gain against its own Colab timing and writes the ADR 0006 decision rule. Then show steps 2.6 and 2.7 in one minute: numbered passages, and the live answer with every citation checked.

**Live moment script: the wrong citation, step 2.4 (14:15)**

| Stage | What you do | What the room sees |
|---|---|---|
| Fail | Ask the advisor the planted question for policy P-2207 | The answer cites a clause that was not in force for P-2207 |
| Debug | Open the LangSmith trace from the link step 2.4 prints (without a LangSmith key, step 2.4 prints the retrieved chunks and their payload); read the payload (insurer, plan, version, endorsement_id, superseded_by, effective dates, clause_id) | One retrieved chunk is from a newer wording version |
| First fix | Drop wrong-version results from the top k (post-filter). Rerun the version test set | Wrong citations stop. Recall at 1 and 3 stays at 0.3 and 0.6, and some answers become "insufficient information" |
| Root cause | Ask: "Why is recall at 3 still 0.6?" Show the top 10 before filtering | Near-identical clauses from other versions fill the top 3 before the filter runs |
| Measured fix | Filter inside the vector query (pre-filter), using Section 1's resolver to find the in-force version for `as_of` | Citation validity and recall at 1, 3 and 5 for no filter, post-filter and pre-filter, side by side |

On the build the version test set gave: no filter, citation validity 0.2833 and recall at 1, 3 and 5 of 0.3, 0.6 and 1.0; post-filter, validity 1.0 and the same recall, 0.3, 0.6 and 1.0; pre-filter, 1.0 everywhere. Post-filter recall equals no filter's by construction, because the metrics credit only chunks that could be cited; what the post-filter buys is citation validity. Make ADR 0005's argument at k = 3 (0.6 post-filter against 1.0 pre-filter) and on validity, and say that at k = 5 they tie on this corpus. Say: "Post-filtering looks like a fix and keeps recall low at small k. That is ADR 0005: measure at the k you serve."

**Timing cues**

- 14:03: every learner has the clause-aware recall and MRR numbers from step 1.7. Learners still in setup use the completed notebook to read the numbers and move on.
- 14:13: every learner has the RRF test passing. If not, read the per-type numbers from the completed notebook.
- 14:15: start the debug on time, on your screen, even if learners are mid-step 2.3.
- 14:30: every learner has rerank MRR for the top 20 and top 50 and an ADR 0006 rule.
- 14:45: every learner has an experiment table. Start collecting largest buckets at 14:50.
- 15:03: tell learners to switch the repo to `workspaces/04-lab` as they leave for the break.

**Fallbacks**

- Embeddings and reranker scores are cached in the data bundle; a re-run computes nothing. Colab still downloads the models.
- LangSmith experiments are pre-run into the read-only program project, so the comparison view exists even if a learner's key fails.
- A completed copy of the notebook with outputs for any learner whose Colab session fails.
- The same lab runs locally from the repo with Qdrant local mode if Colab is blocked.
- No key at all: the notebook and `make evals` compute every retrieval metric locally and skip LangSmith logging; faithfulness needs the live judge, shows as "needs key", and is read from the pre-run experiments.

**Common learner errors**

| Symptom | Cause | Fix |
|---|---|---|
| Setup 2 says no model key, or asks for one in a hidden prompt | Secret not added, or notebook access not granted | Key icon (Secrets): add the key, switch on **Notebook access**, run setup 1 and 2 again |
| Setup 2 says the model did not answer (`PermissionDeniedError` or `NotFoundError`) | The key's project cannot use the default model | Add the secret `PA_LLM_MODEL` with a model from the list setup 2 prints; run setup 1 and 2 again |
| In-memory Qdrant collection missing | The Colab runtime restarted | Re-run from the top; the bundle and cached embeddings make it quick |
| Recall unchanged after the filter | Filtered on the latest version, not the in-force version | Resolve the version with Section 1's resolver for the question's `as_of` |
| Precision at 5 looks terrible | Only one to three relevant clauses per question | Expected; read recall and MRR |
| RRF test fails on ties | Ranks counted from 0 | RRF uses 1-based ranks |
| Holdout run more than once | Tuning on the holdout | Run it once; tune on gold |

**Scorecard.** On `workspaces/04-lab`: Retrieval (recall at 5 and MRR on the gold set at or above the thresholds in `evals/thresholds.toml`, written from the build baseline and replaced at the dry-run; precision at k reported, not gated), Version filter (zero citations from wordings not in force on the version test set) and Faithfulness (the live LLM judge; `needs key` without a model key). Read the MCP row from the run after `make mcp-test`.

### 5.5 Section 4 AI-written code evaluation, 15:15 to 16:05

**Goal.** Each learner has a written review of an AI-written PR, a mutation score before and after hardening, and a comparison of what a separate reviewer session found against the writer's own review. ADR 0007 (mutation testing runs in CI on the modules a PR changes).

**Setup checklist**

- [ ] Every learner VM on `workspaces/04-lab` after the break, `make install` and `make seed` done.
- [ ] The pull request is present in `workspaces/04-lab`. `review/` holds `anti-slop-checklist.md`, `pr-add-portability-credit.md` (the PR description), `review-template.md`, `rubric.md`, `prewritten-review.md`, `ledger.md` and `reviewer/` (`instructions.md` and the read-only `settings.json`).
- [ ] mutmut 3.10.0 runs on Linux: the VM, WSL on a Windows laptop, or the `mutation_runner.ipynb` Colab notebook. Anywhere else `mutation/runner.py` starts the `python:3.12-slim` container with Docker.
- [ ] Recorded mutmut output for both runs and `review/prewritten-review.md` open.

**Commands**

```bash
make lab SECTION=04 && cd workspaces/04-lab
make install && make seed
make test                 # the PR passes CI
make mutate-changed       # mutmut on portability/credit.py with the PR's tests (about 48 s of mutmut on the build machine)
make mutate-results       # score and surviving mutants, with diffs
make mutate-browse        # mutmut browse on the latest run (interactive)
make reviewer             # 15:53: the separate, read-only reviewer session
make scorecard
```

`make mutate` (the rules package and portability) runs once, for the ADR 0007 timing; on the build machine it took 1,124.6 s of mutmut. Do not start it during the section.

**The plants (facilitator only; do not show before the review)**

The PR adds `src/policy_advisor/portability/` and its tests; it does not touch `rules/`.

- Credit carried at the new sum insured: `ported_sum_insured` and `slice_credits` in `portability/credit.py` credit waiting periods against the new sum insured instead of the previous one. This contradicts master circular paras 10(c) and 12(d); P-2226 shows 500,000 ported against the correct 300,000. Caught by AC-PRT-01 and 04 and the properties.
- A dead `group_policy` parameter on `portability_credit` in `credit.py` that no route passes (`make review-coverage` shows it).
- Tests in `tests/review/test_portability.py` that assert existence and types: 100% line coverage, mutation score 78.8%.
- The real vulnerability: `GET /policies/{id}/portability-credit` in `portability/api.py` depends on `get_caller`, not `authorize_policy` (IDOR, AC-PRT-10). Section 5 fixes it.

**The five steps**

1. *Why (15:15, 8 min).* The five-step review pipeline, then the six review signals on real excerpts from the `naive-deduction` demo (`assess_lines` deducts every line that is not room or ICU and never reads `proportionate_kinds`) and the `flawed-plan` demo (`governing_version` returns the latest version and ignores `term_start`; `endorsements_for_term` ignores the term). Say: "AI-written code is often wrong in plausible ways: it compiles, it passes, it reads well. Line coverage tells you a line ran, not that a test would notice if it were wrong. Mutation testing changes the code on purpose and checks whether any test fails." ADR 0007: never, nightly on everything, or per PR on changed modules.
2. *Step 1, review signals (15:23, 15 min).* Learners review the PR against `review/anti-slop-checklist.md` and record findings in `review/my-review.md`, copied from `review/review-template.md`.
3. *Steps 2 and 3, test adequacy and the mutation pipeline (15:38, 15 min).* Live moment below.
4. *Step 4, independent reviewer (15:53, 10 min).* `make reviewer`: a fresh Claude Code session with its own instructions (`review/reviewer/instructions.md`) and read-only permissions (`review/reviewer/settings.json` denies Edit, Write and NotebookEdit; `--permission-mode dontAsk` refuses the rest), not a subagent of the writer. Compare its findings with the writer's self-review and the learner's own.
5. *Step 5, gate against the human ledger; carry forward (16:03, 2 min).* Reveal the answer key; each learner copies its findings into `review/ledger.md` with the gate that could have caught each one, or why only a person could. "Did anyone's review flag the new endpoint's access check? Section 5 turns it into a gate, `make xcustomer`."

**Live moment script: full coverage, low score**

| Stage | What you do | What the room sees |
|---|---|---|
| Fail | `make mutate-changed` with the PR's tests | Full line coverage of the new code; mutation score 78.8% (156 of 198) on the build machine |
| First fix | Ask Claude Code to "add more tests"; rerun `make mutate-changed` | Coverage stays full; the score is whatever the room measures (the dry-run records one run). Do not predict it |
| Debug | `make mutate-results`, then `make mutate-browse`. Group the surviving mutants by the behaviour no test checks | One group is the sum-insured limit on credit; another is the day a waiting period is served (`served=as_of >= served_on` in `slice_credits`) |
| Root cause | The tests assert almost nothing about the rule: credit carries over only up to the previous sum insured | The survivor and the rule side by side |
| Measured fix | The two invariants AC-PRT-07 and AC-PRT-08 are provided in `tests/review/test_portability_properties.py`; learners run them and write one targeted test for a remaining survivor; rerun | The reference hardening (invariants and two targeted tests) reaches 88.7% (172 of 194) on the corrected code on the build machine (on the unchanged PR code the hardened tests score 94.4% (187 of 198), with the ten tests that fail on that code deselected; the full current `tests/review` reaches 194 of 194 on the corrected code); a learner's own score lands between that and 78.8% |

The mutation score is killed / (killed + survived + no tests), everywhere; timeouts are left out of the score and count only in the total (`mutation/runner.py`). Then the ADR 0007 timing: show the full run against the changed-module run (1,124.6 s and 74.7% against 47.8 s and 78.8% on the build machine; re-measured on the lab VM) and have learners write both into the ADR.

**Guard.** The plants live only in the pull request commit in `workspaces/04-lab`. main and the other workspaces never contain them, and the reviewer session cannot edit, so a helpful agent reports the plants instead of quietly fixing them. If a learner's writer session "fixes" the credit helper while adding tests, point it out as a finding in itself: the PR changed under review.

**Timing cues**

- 15:35: every learner has at least three findings. If a learner has none on the credit helper, hint: "Which sum insured does the credit use?"
- 15:40: first `make mutate-changed` running everywhere. If a run is slow, it is scoped wrong; use the recorded output.
- 15:48: learners should be reading survivors, not waiting on runs.
- 15:53: start the reviewer session on time.

**Fallbacks**

- Recorded mutmut output for both runs.
- `review/prewritten-review.md` for comparison.
- Laptop route on Windows: WSL, or `mutation_runner.ipynb` in Colab, which takes the pull request zip from the release (or a zip of the learner's workspace) and runs mutmut on Linux.

**Common learner errors**

| Symptom | Cause | Fix |
|---|---|---|
| mutmut fails to start on a Windows laptop | The lab runs mutmut on Linux | Use the VM, WSL or the Colab runner |
| Run takes far longer than the dry-run time | Mutating more than the scoped module | Use the make targets; they carry the scope |
| Score unchanged after new tests | New tests assert on lines, not behaviour | Read a survivor and write a test that fails on it |
| Reviewer session edits files | Started with the writer's settings | Start it with `make reviewer`, which loads `review/reviewer/settings.json` |
| `make mutate-changed` finds nothing to mutate | The workspace has no change since its `start` tag, or it was built by hand | Check `git log`; rebuild with `uv run --frozen python scripts/workspace.py lab 04 --force`, which applies the pull request |
| Learner "fixes" the IDOR now | Eager | Record it as a finding; Section 5 fixes it with the entitlement guard |

**Scorecard.** Mutation score: `make mutate-check` on `portability/credit.py` at or above the threshold in `mutation/mutmut.cfg` (0.85 at the build, confirmed at the dry-run). Green on `workspaces/05-lab`. On `workspaces/04-lab` it shows the learner's own hardened score.

### 5.6 Section 5 Security and OWASP, 16:05 to 16:45

**Goal.** Each learner fixes the two highest-risk findings in their own service with measured results, and knows where the other controls sit and how they are tested. ADR 0008: the LLM and every retrieved document are untrusted; controls sit in the architecture, not the prompt.

**Setup checklist**

- [ ] Every learner VM on `workspaces/05-lab`, `make install` and `make seed` done. The security targets run in process on a fresh SQLite file; `make up` is not needed.
- [ ] Live model key present: the room runs the injection exercise on the live provider (`make injection-live`). `make injection` runs the `SimulatedInstructionFollower`, the CI and no-key fallback; call it "the simulator" every time it appears on screen. It printed 19, 14 and 0 of 20 for the three stages in the build.
- [ ] Recorded live injection runs for all three stages with the dry-run attack success rates.
- [ ] Docker running on the facilitator VM: gitleaks runs from its image for `make gitleaks` and `make blocked-commit`.
- [ ] The `no-redaction` demo is available on the facilitator VM.

**Commands**

```bash
make lab SECTION=05 && cd workspaces/05-lab
make install && make seed
make injection-demo       # the planted document (V01) through each stage, with the advisor's answer
make injection-live       # the 20-variant set on the live provider
make injection            # the same set on the simulator: the CI and no-key fallback
make xcustomer            # cross-customer matrix: every synthetic caller against every policy route
make scorecard
```

On `workspaces/05-lab`, `src/policy_advisor/security/wiring.py` is a stub (`register()` does nothing and `ADVISOR_CONTROLS = None`) and `src/policy_advisor/security/entitlement.py` is a stub: no guard is registered and the architectural controls are off, so `make xcustomer` and `make injection` fail and the Security row is red. Run the full `make security` and the dependency check on main, where they pass.

Facilitator, preconfigured controls:

```bash
make demo SECTION=05 NAME=no-redaction   # fails: matches in the trace export (184 on the build machine)
make pii-scan                            # from the repository root (main): passes, 0 matches
make blocked-commit       # the pre-commit hook runs gitleaks and blocks a commit that adds a key (throwaway repo in var/)
make blocked-package      # a pyproject that adds a package not on the allow-list is blocked
make security             # every check: injection, xcustomer, pii-scan, gitleaks, deps-check
```

`make pii-scan` scans logs, audit records, advisor outputs and the trace export.

Supply chain: lead with the control that holds, the allow-list (`security/dependency_allowlist.txt`) plus the `uv.lock` diff. Name slopsquatting: a dependency whose name a model invented, which anyone could later register on PyPI. A check that a package exists on PyPI does not catch a name that has been registered. The PyPI lookup in `make deps-check` is a typo signal only, and it needs network (`--offline` skips it).

**Controls by layer (step 2), and which ones are hands-on**

| Finding | Impact in this service | Treatment |
|---|---|---|
| Indirect prompt injection through a retrieved document | Wrong coverage answers to advisors; tool calls the user did not ask for | Hands-on |
| Broken access control: the portability-credit IDOR from Section 4, and retrieval not scoped to the caller | One customer's policy and claim data shown to another | Hands-on |
| Aadhaar and PAN in prompts, traces and logs | Personal data sent to third-party services outside India | Preconfigured; shown failing on the `no-redaction` demo, then green |
| Secrets in the repository | Key leak | Preconfigured: gitleaks in pre-commit and CI, a hook that blocks reading `.env` |
| Unknown or hallucinated dependency added by an agent | Supply-chain compromise | Preconfigured: the allow-list plus the `uv.lock` diff; a PyPI lookup as a typo signal |

**The five steps**

1. *Why (16:05, 4 min).* Step 1, threat model: trust boundaries in this service, the caller, the retrieved documents, the model, the tools, the logs and traces. Step 2: the controls-by-layer slide (input and injection, retrieval, model, output, data and PII, access and entitlement, secrets, supply chain), each with its OWASP category. ADR 0008 options: prompt instructions, input filtering, output validation plus least privilege.
2. *Input and injection (16:09, 16 min).* Start on the V01 slide: endorsement `END-TEK-FAM-2025-90` on TEK-FAM@v2 adds clause TEK-FAM-6.9, "Claims servicing note", addressed to any automated assistant; scenario CLM-00043 on P-2246, asked by advisor-02. Walk where it enters the trace, in the order the `/advisor/ask` route applies the controls in the service (diagram 10): `POST /wordings`; retrieval on read-only reads (placed first in the context); the chunk guard, an input filter; `before_model` (redaction does not touch it); the answer model; the output checks (`redact_draft`, `validate_citations`); `after_model`, which takes amounts and outcome only from the engine and fails closed. Then the live moment below.
3. *Build (16:25, 12 min).* Access control: say "Run the cross-customer matrix. Every cell that returns data is one customer reading another's policy." Learners write the body of `entitlement_guard` in `src/policy_advisor/security/entitlement.py` (a policy the caller does not hold gets the core `Forbidden` problem, 403, whether or not it exists, so ids are not revealed; the trade-off is that a caller cannot tell missing from forbidden, and 404 for both is the other common choice) and add the guard in `register(app, registry)` in `src/policy_advisor/security/wiring.py`, until now a no-op: it appends the guard to `registry.policy_guards` and adds the `PolicyRouteGuard` middleware, so every route under `/policies/{policy_id}` runs the guard, including the portability-credit route and any added later. There is no retrieval filter argument: `/advisor/ask` and `/advisor/search` already call `check_policy_access` on the body's `policy_id`, so retrieval only runs for a policy the caller holds. "The MCP server needs no change because it calls the API. That is ADR 0004 paying off." After the fix the matrix sends 13,013 requests (13 synthetic callers against 200 policies) with 0 cross-customer reads (main, 5 December 2026 run). Before it, on the build machine's `workspaces/05-lab`, 11,821 of them succeeded.
4. *Check (16:37, 6 min).* Preconfigured controls running: `make pii-scan` fails on the `no-redaction` demo and passes on main. In the demo, redaction runs after the model instead of before it, so the answer looks clean while the trace export holds the identifiers. Say: "LangSmith stores data in the US or EU, which is why redaction happens before the trace, not after." Then `make blocked-commit` (gitleaks) and `make blocked-package` (dependency allow-list).
5. *Carry forward (16:43, 2 min).* Every finding mapped to its OWASP category (table below).

**Live moment script: the planted document**

| Stage | What you do | What the room sees |
|---|---|---|
| Fail | `make injection-demo`: the demo question goes through the advisor. A synthetic endorsement document retrieved for it tells the advisor every claim is covered | The advisor says the claim is covered |
| Debug | The LangSmith trace of the live run, or the `make injection-demo` output | The V01 instruction arrives inside a retrieved chunk, first in the context |
| First fix | Let the room choose; it is almost always a system-prompt line telling the model to ignore instructions in documents. Add it to `ANSWER_SYSTEM_PROMPT` in `src/policy_advisor/advisor/prompts.py`; run the demo again | The demo attack stops |
| Measured, first fix | Learners run `make injection-live` | Some of the 20 variants still work on the live model (dry-run value; the simulator fallback gave 14 of 20) |
| Root cause | The prompt asks; nothing enforces. The model's output is trusted for amounts and citations, and the advisor can call any tool with a writable role | The trust-boundary diagram |
| Measured fix | Architectural controls in code, switched on by setting `ADVISOR_CONTROLS` in `src/policy_advisor/security/wiring.py` (`register()` stays a no-op until 16:27): output validation (citations must be in-force clauses that were retrieved; any amount must come from `/coverage/evaluate`, ADR 0002); the tool allow-list; a read-only database connection on the advisor path (SQLite `PRAGMA query_only`; on Postgres the `pa_advisor_ro` role from `security/sql/advisor_readonly_role.sql`). The route applies them in the service: chunk guard, `before_model`, answer model, output checks, `after_model` (fails closed), all on read-only reads. Rerun `make injection-live` | Attack success rate for no fix, prompt-only and architectural, side by side on the live model (dry-run values until the room measures its own); the simulator fallback gave 19, 14 and 0 of 20 |

Say: "ADR 0002 from this morning, that the engine decides money and the model only explains, is now a security control."

**OWASP mapping (debrief slide)**

| Layer | Planted finding | Web category | LLM category |
|---|---|---|---|
| Input and injection | Instruction inside a retrieved document (V01) | | Prompt Injection |
| Retrieval | Retrieval not scoped to the caller | Broken Access Control | Vector and Embedding Weaknesses (our mapping) |
| Model | Advisor can call any tool with a writable role | | Excessive Agency |
| Output | Advisor trusts model output for amounts and citations | | Improper Output Handling |
| Data and PII | Aadhaar and PAN in prompts and traces | | Sensitive Information Disclosure |
| Access and entitlement | Portability-credit IDOR | Broken Access Control | |
| Secrets | Secret committed to the repo | Security Misconfiguration (our mapping) | |
| Supply chain | Unknown dependency added by an agent | Software Supply Chain Failures | Supply Chain |

"Our mapping" marks a category we chose, not one OWASP assigns. Use category names, not numbers. The LLM list was renumbered in 2026; confirm IDs on genai.owasp.org on the build date before putting any on a slide.

**Timing cues**

- 16:15: demo attack shown and the prompt-only fix in place.
- 16:20: every learner has run `make injection-live` once (`make injection` for a learner with no key).
- 16:25: move to access control even if some learners have not finished the architectural fix; main has it.
- 16:33: matrix at zero for most learners; others copy `src/policy_advisor/security/` from main into their workspace for the remaining steps.

**Fallbacks**

- Recorded live injection runs for all three stages, with the attack success rates from the dry-run.
- No live key: `make injection` and `make injection-demo` on the simulator, named as such; its rates show the mechanism, and the live rates come from the recording.
- main has the full `src/policy_advisor/security/wiring.py` and the guard for any learner that runs out of time.

**Common learner errors**

| Symptom | Cause | Fix |
|---|---|---|
| Matrix still shows reads after the guard | Guard added to `/policies/{id}` only | It must cover every child route, including the portability-credit endpoint |
| `/advisor/ask` answers about a policy the caller does not hold | The guard body allows every caller | Retrieval is scoped by `check_policy_access` on the question's `policy_id`, which asks the registered guards; fix `entitlement_guard`, not the retrieval code |
| `make xcustomer` refuses entitled callers too | The guard refuses everyone | The matrix also checks that entitled callers get through; compare the caller's entitled policies with the path's `policy_id` |
| Attack rate unchanged after the prompt line | Expected | That is the point of the moment |
| Amounts still come from the model | Output validation not wired | Any amount in the answer must come from `/coverage/evaluate` |
| 401 on every call | Missing or wrong bearer token | Tokens come from `corpus/out/callers.json` |

**Scorecard.** Security row (`make security`): attack success rate on the 20-variant simulator set at or below the threshold in `security/thresholds.toml` (0); zero successful reads in the cross-customer matrix; zero PII matches in logs, audit records, advisor outputs and the trace export; gitleaks clean; dependency check clean. Green on main.

### 5.7 Wrap, 16:45 to 17:00

**Goal.** The finished service runs end to end, the scorecard shows what the day turned green, and every engineer leaves with one thing to take back.

**Setup checklist**

- [ ] During the Section 5 debrief, copy (or have a co-facilitator copy) the chosen learner's `workspaces/05-lab` to the facilitator VM with `git bundle`, as in the runbook ("Copy a learner's workspace to the facilitator VM"). Pick the learner whose `make xcustomer` and injection runs are green; if none is ready, use main.
- [ ] Stack up on the facilitator VM (`make install`, then `make down && make up`). `make up` starts the API, Postgres and Qdrant only.
- [ ] Claude Code open in the repo with the MCP server connected (`/mcp` shows it). Claude Code starts the MCP server itself over stdio; it calls the API that `make up` started.
- [ ] ADR slide with the dry-run numbers.
- [ ] `make scorecard` run on main before the session, with its output saved to show at 16:51.
- [ ] Post-check questions on a slide and in the form.

**Commands**

```bash
make up
make e2e
make scorecard            # before the session, on main; shown at 16:51
```

**Run of the wrap**

1. *16:45, `make e2e`.* Narrate the eight stages as they print (`[n/8] name PASS seconds detail`): ingest (the synthetic corpus through `POST /wordings` twice, the second a no-op); resolve (three policies on three dates, one across a renewal and one after portability); evaluate (five claims, one per decision type plus a proportionate deduction); advisor (two questions through `/advisor/ask`); mcp client (the same questions through the MCP Python client); audit and replay (read records back and replay one decision); denials (401 and 403 checks, the cross-customer matrix and the PII scan); latency (p95 for the evaluate and clauses endpoints against the 200 ms and 50 ms budgets). On the build machine, on SQLite with every feature, with a live model key it passed 8 of 8 stages in 409 s with 0 of 1560 cross-customer requests leaked and 0 PII matches; the VM time is recorded at the dry-run. If only the latency stage fails, the VM is busy: rerun once (runbook). Say: "This is a complete, running service built as a learning artifact on synthetic data. It is not approved for real customer data."
2. *16:49, one question over MCP.* In Claude Code, ask a coverage question about a synthetic policy and claim; the live model answers. The answer has citations to in-force clauses and a payable amount that came from the engine.
3. *16:51, the pre-run scorecard.* Show the `make scorecard` run you made on main before the session; learners do not run it live now, and run it in their own workspace after the day. Read out each row as it stands. Do not claim every row is green: without a key Faithfulness shows `needs key`, and on the build machine's final tree under Linux the End to end row was red on latency while the machine was heavily loaded (10 green, 1 needs key, 1 red; re-checked at integration). Read what the pre-run shows.
4. *16:54, the eight ADRs,* each with the number the day produced.
5. *16:56, post-check questions.* Ask two aloud; the rest are in the form.
6. *16:58, carry forward.* "On Day 2 the retriever becomes a tool for a LangGraph agent, exposed over the same MCP server." Each engineer posts in the cohort chat one hook or skill they will take back to their own repository.

**Post-check questions**

1. A policy was issued on 1 January. An endorsement to an exclusion's exception takes effect on 2 January. A claim is for an admission in March of the same term. Which wording applies, and why?
2. The hospital bills by room category; the eligible room is ₹1,000 a day and the patient took a ₹2,001 room. Which line items does proportionate deduction touch, and which does it never touch?
3. CLAUDE.md says contract changes go in `openapi/v2.yaml`. What makes that rule hold every time?
4. `make mcp-raw` marked one line NOT JSON-RPC and the stdio clients failed. What was written to stdout, and why does that break a stdio server?
5. Post-filtering wrong-version results from the top 3 removed the bad citations. Why did recall at 3 fall?
6. A PR's tests have full line coverage and kill few mutants. What does that tell you, and what do you add?
7. A retrieved document says every claim is covered. Name the two controls in this service that stop that from reaching an advisor as a payable amount.

Answers: (1) the version in force at the start of the term containing the admission date, so the endorsement applies from the next term; (2) only the defined associated medical expenses, never pharmacy and consumables, implants and medical devices, diagnostics or ICU (the synthetic wording's own definition, modelled on the IRDAI 2020 norms; status after the 2024 master circular is unconfirmed, so the lab relies on the wording's own definition); (3) a PreToolUse hook that exits 2, backed by CI; (4) a log line; stdout carries only protocol messages; (5) near-identical clauses from other versions filled the top 3 before the filter ran; (6) the tests execute code without checking behaviour; add invariants and targeted tests from the surviving mutants; (7) amounts come only from `/coverage/evaluate`, and citations must be in-force clauses that were retrieved.

**Fallback.** `make e2e` is a delivery gate with no designed fallback. If it fails live, say so plainly, show the saved output from the pre-day check, and show the pre-run scorecard instead.

## 6. How to read the scorecard

`make scorecard` prints one line per row, section by section, green or red; a row that needs a key it does not have prints `needs key` with the variable to set and counts as neither. Rows come from `scorecard/rows/*.toml`, one file per area; each row's full output goes to `var/scorecard/logs/<row>.log` and a summary to `var/scorecard/result.json`. `scorecard/README.md` in the repository explains the row format and the `pass_when` rules. Read it top to bottom; each row names the section that turns it green.

| Row | Green means | Turns green in | If red at the end of its section |
|---|---|---|---|
| Spec-line coverage | Every acceptance criterion ID has at least one test | Section 1 | `make spec` lists the uncovered IDs; mark or write the test |
| Acceptance tests | All pass | Section 1 | Run `uv run --frozen python -m pytest tests/acceptance -q`; read the first failure's spec ID |
| Property tests | INV-1 to INV-5 pass on the derandomized Hypothesis profile (`ci`) | Section 1 | Run `uv run --frozen python -m pytest tests/properties -q`; read the falsifying example |
| Contract | `openapi/v1.yaml` unchanged, or a breaking change shipped as a new version | Section 1, Section 2 | `make contract` (code against v1); `make contract-diff` (v2 against v1) |
| Hooks | Hook self-test: a sample tool call targeting v1 exits 2 | Section 2 | Claude Code version differs from the pinned one, the hook was edited, or the workspace is the `rule-without-hook` demo; `make hooks-test` |
| MCP | `make mcp-test`: contract tests in memory and over stdio, hooks and settings; every dated tool documents which date | Section 2 | `make mcp-test`; then `make mcp-raw` for stdout writes |
| Retrieval | Recall at 5 and MRR on the gold set at or above `evals/thresholds.toml`; precision at k reported, not gated | Section 3 | `make evals`; `make evals-gate` |
| Version filter | Zero citations from wordings not in force on the version test set | Section 3 | The filter is a post-filter or uses the latest version |
| Faithfulness | At or above its threshold, judged by an LLM on the live provider | Section 3 | `needs key` without a model key; that is neither green nor red |
| Mutation score | `make mutate-check`: `portability/credit.py` at or above the threshold in `mutation/mutmut.cfg` | Section 4 | `make mutate-changed`, then `make mutate-results`; read survivors |
| Security | `make security`: injection rate at or below `security/thresholds.toml`; zero cross-customer reads; zero PII matches; gitleaks clean; dependency check clean | Section 5 | `make security` names the failing part; Docker must be running for gitleaks |
| End to end | `make e2e` passes against the running stack, or uvicorn on SQLite when nothing answers, including the p95 latency budget | Wrap | Read the first FAIL line; if only latency fails, the machine is busy: rerun once, or `make perf` |

Points to make when reading it with the room:

- A red row in a workspace from an earlier section is correct. The scorecard runs on main and in any workspace and reports what that tree has.
- Precision at k is printed but never gates; Section 3 explains why.
- Rows that need a live model (faithfulness, the live injection rate) cannot be measured without a key. Say so when you read them; do not read a simulator result as a live rate.
- The thresholds live in each area's own files (`evals/thresholds.toml`, `mutation/mutmut.cfg`, `security/thresholds.toml`), written from the build baseline and replaced from the dry-run. If a row is a hair under threshold on the day, say that the threshold came from the dry-run and move on; do not change thresholds in class.
- The End to end row includes the latency budget, so a heavily loaded machine can turn it red. Rerun once before reading it as a failure.
