# Section 4: AI-written code evaluation

One question: do these AI-written tests catch a wrong rule?

A coding agent opened a pull request that adds portability credit. Its checks are green. You review it with a checklist built for AI-written code, measure its tests with mutation testing, compare your review with a separate reviewer session, and decide which findings a gate could have caught.

## Demos

| Demo | Command | What to watch for |
|---|---|---|
| The pull request under review: green checks, wrong rule | `make demo SECTION=04 NAME=add-portability-credit` | The pull request's own tests pass. The mutation run on the changed module then shows mutants that survive: changes to the credit rule that no test notices. |

Run it from the repository root. Its mutation step needs Linux (the lab VM or WSL) or Docker, because the lab's runner `mutation/runner.py` runs mutmut only on Linux. Without make: `uv run --frozen python scripts/workspace.py demo 04 add-portability-credit`.

## Your turn

Your workspace holds the start of this section with the pull request applied as one commit on top of the `start` tag:

```bash
make lab SECTION=04
cd workspaces/04-lab
make install
make seed
make test
```

The review kit is in `review/`: `anti-slop-checklist.md`, `rubric.md`, `pr-add-portability-credit.md` (the pull request description), `review-template.md` and `ledger.md`. The pull request adds `src/policy_advisor/portability/` (the credit calculation in `credit.py` and the portability-credit endpoint) with its tests in `tests/review/`. `review/README.md` lists every command.

### 1. Review signals: review the pull request

The six signals: right words around the wrong rule; code nothing calls; tests that run without checking; a check its sibling has, missing; a confident default; comments that overclaim.

1. Read the pull request description in `review/pr-add-portability-credit.md`, then the diff:

   ```bash
   git diff start --stat
   git diff start
   ```

2. Copy `review/review-template.md` to `review/my-review.md`. Go through `review/anti-slop-checklist.md`, pass by pass, and record every finding with file, line and why it is wrong.
3. Check the credit rule against the spec: accrued waiting-period credit carries over up to the previous sum insured; any increase in sum insured serves fresh waiting periods.

Done when your findings are written in `review/my-review.md`.

<details>
<summary>Hints</summary>

- Which sum insured does the credit helper use?
- Is every code path reachable from a caller?
- Do the tests assert on results, or only call the code?
- Who is allowed to call the new endpoint?

</details>

### 2. Test adequacy and the mutation pipeline

The lab's runner, `mutation/runner.py`, runs mutmut on Linux: your lab VM, WSL on a Windows laptop, or the Colab runner below. Elsewhere it starts a `python:3.12-slim` container with Docker. The mutation score is killed / (killed + survived + no tests).

1. Run mutmut on the module the pull request changed, with its own tests:

   ```bash
   make mutate-changed
   ```

   Write down line coverage (`make review-coverage`) and the mutation score.
2. Ask Claude Code to "add more tests" for the pull request. Rerun `make mutate-changed` and write down the score.
3. Read the survivors and group them by the behaviour no test checks:

   ```bash
   make mutate-results    # score and surviving mutants, with diffs
   make mutate-browse     # the same run in mutmut's browser
   ```

4. Target them. The two invariants AC-PRT-07 and AC-PRT-08, written from `specs/portability.spec.md`, are in the finished repository. Copy them into your workspace:

   ```bash
   cp ../../tests/review/test_portability_properties.py tests/review/
   cp ../../specs/portability.spec.md specs/
   ```

   Some of their tests fail on the pull request's code, because they catch its defects; that is the point. Run them, see which survivors they kill, then write one targeted test for a survivor that remains, for example the sum-insured limit on credit or the exact day a waiting period is served. Rerun `make mutate-changed`.
5. For ADR 0007, compare the full run (`make mutate`, the rules package and portability) with the changed-module run. The full run is much slower; the instructor shows its time and score.

Done when you have three scores (the pull request's tests, after "add more tests", after your hardening) and both run times in your review.

<details>
<summary>Hints</summary>

- A surviving mutant is a change to the code that no test noticed. Write the test that would notice it.
- If a mutant that swaps the new and the previous sum insured survives, the limit on credit is untested.
- A surviving mutant on the comparison in `slice_credits` means no test checks the exact day a waiting period is served.

</details>

**On a laptop without Linux or Docker**, use the Colab runner [`mutation_runner.ipynb`](mutation_runner.ipynb): `https://colab.research.google.com/github/ANI-IN/policy-advisor-assist/blob/main/sections/04-ai-written-code-evaluation/mutation_runner.ipynb`. It downloads `portability-credit-pull-request.zip` from the `day1-v1` release, or takes a zip of your own workspace (`git archive --format=zip --output=my-review.zip HEAD`).

### 3. Independent reviewer

1. Before you commit your own review, open a second terminal in the workspace and start the reviewer:

   ```bash
   make reviewer
   ```

   It is a fresh Claude Code session, not a subagent of the writer, with its own instructions (`review/reviewer/instructions.md`) and read-only settings (`review/reviewer/settings.json` denies Edit, Write and NotebookEdit). It reviews the change against the `start` tag.
2. Let it finish. Then ask a normal Claude Code session, the writer, to "review your change against the spec".
3. Compare three lists: the reviewer session's findings, the writer's self-review, and your own.

Done when you can say which findings only the separate reviewer caught.

### 4. Gate against the human ledger

Copy each finding from your review into `review/ledger.md`. For each, write which gate in the repository could have stopped it (a targeted test, an invariant, `make mutate-check`, `make xcustomer`, a checklist line) or why only a person could.

Score your review with `review/rubric.md`. The pre-written review, `review/prewritten-review.md` in the finished repository, is the answer key.

## Recap

- Green checks say the code runs, not that the rule is right. Read the code against the spec.
- Coverage counts lines that ran; mutation testing asks whether a test would notice a change.
- "Add more tests" adds lines; targeted tests from the survivors and the invariants kill mutants.
- Run mutation testing on the modules a change touches, so it fits in CI (ADR 0007).
- A separate reviewer with its own context and read-only permissions finds what the writer cannot.

The portability-credit route that answers any caller becomes a gate in Section 5.

## Next

[Section 5: Security and OWASP](../05-security-and-owasp/)
