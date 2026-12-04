# Learner guide

Day 1 of the acceler Agentic AI Engineering Program, `policy-advisor-assist`.

Today you build one service, `policy-advisor-assist`, across five sections. It stores insurer policy wordings as versioned clause trees, works out which clauses were in force for a policy on a date, and decides whether a hospitalisation claim is covered and for how much, citing every clause it used. Later sections add MCP access for agents, retrieval with citations, a review of an AI-written pull request, and security controls.

All data is synthetic. The insurers are Alder Health (synthetic) and Teak General (synthetic). Customer names, Aadhaar-format and PAN-format strings are generated and belong to nobody.

## Your setup

- Your own lab VM, with `policy-advisor-assist` cloned. You work on it alone all day. Commands in this guide are typed in a terminal there; they need GNU make, which the VM has. If you were told to use a Windows laptop without WSL, [local_setup_windows.md](local_setup_windows.md) gives the PowerShell command for each `make` target.
- Claude Code, started with `claude` in the folder you are working in.
- A browser signed in to Google for the Section 3 Colab notebook.
- A model key. Every model step runs on a live provider, OpenAI or Anthropic, chosen by `PA_LLM_PROVIDER` with `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` set in `.env` at the repository root. Embeddings and the reranker always run locally on CPU, with no key.
- `make precheck` passed during [pre-work](prework.md). If it did not, tell the instructor before the day starts.
- Tests run as `uv run --frozen python -m pytest ...`. Some Windows endpoint policies block the `pytest.exe` launcher, and the module form avoids it; the Makefile uses it too.

## The sections

| Section | Folder |
|---|---|
| 1. Spec-driven development | [sections/01-spec-driven-development](../sections/01-spec-driven-development/) |
| 2. CLAUDE.md, skills, hooks and MCP | [sections/02-claude-md-skills-hooks-mcp](../sections/02-claude-md-skills-hooks-mcp/) |
| 3. RAG and vector databases | [sections/03-rag-and-vector-databases](../sections/03-rag-and-vector-databases/) |
| 4. AI-written code evaluation | [sections/04-ai-written-code-evaluation](../sections/04-ai-written-code-evaluation/) |
| 5. Security and OWASP | [sections/05-security-and-owasp](../sections/05-security-and-owasp/) |

Each section's `README.md` has what the section is about, its demos with what to watch for, your lab with "done when" checks, and a recap. Follow them in order.

## How a section runs

1. Why: the section's one question and the ideas you need.
2. Break, debug, measure: something fails on synthetic data, and you debug it and measure the problem.
3. Build: you fix it.
4. Check: a scorecard row turns green, or an experiment shows the change.
5. Carry forward: what the next section uses.

## Your lab workspace

Each lab runs in its own workspace, a full copy of the repository at the start of that section:

```bash
make lab SECTION=01
cd workspaces/01-lab
make install
make seed
```

The workspace has its own git history, with a `start` tag on the starting state, so `git diff start` shows everything you changed. Commit as you go. Your `.env` stays in the repository root and is never copied into a workspace.

Demos run the same way from the repository root, `make demo SECTION=01 NAME=naive-deduction`, and fail on purpose. `make sections` lists every lab and demo.

## If you fall behind

You never lose a section. Commit what you have in your workspace, go back to the repository root and build the next section's lab. It starts from the finished state of the section before:

```bash
git add -A && git commit -m "wip"     # inside your current workspace
cd ../..
make lab SECTION=02
```

`docs/runbook.md` covers starting, resetting and re-seeding the service and recovering from common failures.

## The scorecard

```bash
make scorecard
```

prints one line per row, red or green, section by section. In the Section 1 workspace it is all red, except Faithfulness, which shows `needs key` when no model key is set: it is an LLM judge and runs only with a key. Each section's README says which rows it turns green. A red row for a later section is expected.

## The wrap

1. Watch `make e2e` run the finished service end to end, then one advisor question through Claude Code over MCP, answered by the live model.
2. The instructor shows a scorecard run made on the finished service (the repository root) before the session. After the day, run it in your own Section 5 workspace:

   ```bash
   make scorecard
   ```

   End to end includes a latency budget, so a busy machine can turn it red; rerun once before you read it as a failure.
3. Answer the post-check questions.
4. Post in the cohort chat one hook or skill you will take back to your own repository.

Day 2 starts from here: the retriever becomes a tool for a LangGraph agent, exposed over the same MCP server.
