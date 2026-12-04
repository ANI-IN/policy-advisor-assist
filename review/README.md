# Section 4: reviewing AI-written code

Everything you need to review the portability credit pull request and measure its tests.

| File | Use it for |
|---|---|
| `pr-add-portability-credit.md` | The pull request description the coding agent wrote. It is part of what you review. |
| `anti-slop-checklist.md` | The six passes of a review of AI-written code. Work through them in order. |
| `review-template.md` | Copy to `review/my-review.md` in your workspace and fill it in: findings, mutation table, ADR 0007 timing, the three reviews compared, verdict. |
| `ledger.md` | Gate or human: for each finding, which automated gate could have stopped it, or why only a person could. |
| `rubric.md` | Score your review, the reviewer session's and the writer's self-review on the same seven criteria. |
| `reviewer/instructions.md` | The instructions for the separate reviewer session. |
| `reviewer/settings.json` | That session's permissions: read, search, `git diff`, `git log`, `git show`, the test, coverage and mutation targets. Edit, Write and NotebookEdit are denied. |
| `prewritten-review.md` | In the finished repository (main) only: a finished review of the pull request, the answer key. |

## Start

From the repository root:

```bash
make lab SECTION=04
cd workspaces/04-lab
make install && make seed
```

The workspace starts at the `start` tag (the end of Section 3) with the pull request as one commit on top. `git diff start` shows the change under review; your review and tests are commits on top of it.

## Measure

| Command | What it does |
|---|---|
| `make test` | The whole suite, including the PR's tests in `tests/review/test_portability.py` |
| `make review-coverage` | Line coverage of `src/policy_advisor/portability/` by `tests/review` |
| `make mutate-changed` | mutmut on the in-scope modules changed since the `start` tag (ADR 0007) |
| `make mutate` | mutmut on the rules package and the portability credit module, with the fast tests. Much slower than `make mutate-changed`, because it mutates the whole rules package as well; run it once, for the ADR 0007 timing |
| `make mutate-results` | Score, counts and every surviving mutant with its diff, from the latest run |
| `make mutate-browse` | mutmut's own browser over the latest run |

The lab's runner, `mutation/runner.py`, runs mutmut 3 only on Linux. On the lab VM, in WSL or in Colab it runs mutmut directly. Anywhere else, a Windows laptop for example, it starts the `python:3.12-slim` container, so Docker Desktop must be running; the first run downloads the dependencies into a Docker volume and later runs reuse them. Reports are written to `var/mutation/<label>/report.md` and `report.json`. `sections/04-ai-written-code-evaluation/mutation_runner.ipynb` runs the same thing in Colab.

The score is killed / (killed + survived + no tests): a mutant no test runs counts against the tests, the same as one that survives.

## The separate reviewer

A fresh Claude Code session with its own instructions and read-only permissions, not a subagent of the session that wrote the code:

```bash
make reviewer
```

which runs

```bash
claude --settings review/reviewer/settings.json --permission-mode dontAsk \
  --append-system-prompt "$(cat review/reviewer/instructions.md)" \
  "Review the change in this workspace against the start tag. Follow your reviewer instructions."
```

Run it from the root of `workspaces/04-lab`, before you commit your own review, so the reviewer sees the PR and not your findings. `dontAsk` refuses every tool call that the settings do not allow instead of asking you, so the session cannot be talked into an edit. The project's own `.claude/settings.json` and hooks still apply on top.

For the writer's self-review, ask the session that would have written the PR (any Claude Code session in the workspace with the normal settings) to "review your change against the spec", and paste its answer into the comparison table in `review-template.md`.
