# Section 1: Spec-driven development

One question: can an agent build from this spec without guessing?

You turn a vague product requirement into acceptance criteria and invariants an agent can be checked against, review an agent's plan before it writes code, and then drive one ticket, as-of clause resolution, through Claude Code until the tests and the invariants hold.

## Demos

Each demo builds a workspace in `workspaces/` with one change on top of the end of this section, shows the change, then runs the check that catches it. Run them from the repository root.

| Demo | Command | What to watch for |
|---|---|---|
| An agent's plan, implemented step for step | `make demo SECTION=01 NAME=flawed-plan` | INV-3 fails, and Hypothesis shrinks the failure to one policy and an endorsement one day later. The code does exactly what the plan in `specs/drill/flawed-plan.md` said. The plan was the bug. |
| A deduction that also cuts exempt lines | `make demo SECTION=01 NAME=naive-deduction` | INV-5 fails: adding a small pharmacy line does not raise the payable by the same amount, because the deduction cut a line the wording exempts. Read the shrunk example Hypothesis prints. |
| A store that updates wordings in place | `make demo SECTION=01 NAME=mutable-store` | The audit tests and INV-3 fail. Once a stored clause can change, replaying an old decision no longer gives the same answer. This is why wordings are append-only (ADR 0001). |

Without make: `uv run --frozen python scripts/workspace.py demo 01 flawed-plan`. In the demo workspace, `git diff start` shows the change.

## Your turn

Build your workspace and check it starts:

```bash
make lab SECTION=01
cd workspaces/01-lab
make install
make seed
make test        # passes, with skips for the code you have not built yet
```

The resolver is a stub and the scorecard is red. The files you need: `specs/` (`prd.md`, `spec-template.md`, `worksheet.md`, `checklist.md`, `spec.md`, `drill/flawed-plan.md`), the resolver in `src/policy_advisor/resolve/`, and the tests in `tests/acceptance/` and `tests/properties/`.

### 1. Plan review: the flawed-plan drill

1. Open the Claude Code plan for clause resolution in `specs/drill/flawed-plan.md`.
2. Read it against section B of `specs/checklist.md`, the plan-review checklist. Are the files real? Are steps missing? What is assumed without being said? Does it drift from the scope?
3. Decide: approve or reject. Mark the line you would reject it on.

Done when you have marked the line.

<details>
<summary>Hints</summary>

- Read the resolve step. Which date does it use to pick the wording version?
- What does the plan do with the term start it is given?

</details>

### 2. Gap analysis: the PRD line that let it through

1. Name the PRD line that let the flawed plan through. The PRD says "use the policy wording". Does it say whose date: issue, claim, or today?
2. Follow the timeline for synthetic Alder Basic policy P-2109: wording v1, v2 from 1 April 2023 and v3 from 1 April 2025; terms starting 25 January 2023, 2024 and 2025; two endorsements effective 1 July and 1 October 2024; an admission on 15 November 2024. Write down which version and which endorsements apply, and why.

<details>
<summary>Hints</summary>

- The planted gaps are the PRD lines that do not say enough. Gap 1 is temporal: which wording version applies. Gap 2 is endorsement precedence. Gap 3 is the proportionate deduction.
- "Endorsements override base clauses" is too vague. What happens when an endorsement changes only an exclusion's exception?

</details>

### 3. Spec slices and acceptance criteria

The work splits into four agent-sized tickets: T1 ingestion (`POST /wordings`), T2 as_of resolution (`GET /policies/{id}/clauses?as_of=`), T3 rules engine (`POST /coverage/evaluate`) and T4 audit record and problem details. T1, T3 and T4 are built at the end of this section; you build T2.

For the shape of a finished slice, read the `/coverage/evaluate` criteria `AC-EVA-*` in the repository root's `specs/spec.md` (`../../specs/spec.md` from your workspace); your workspace's `specs/spec.md` is a skeleton with that slice left empty. Now write the as_of resolution slice in section 2 of your skeleton:

1. Use `specs/spec-template.md` for the parts of the slice for `GET /policies/{id}/clauses?as_of=`. Its constraints and non-goals are pre-filled.
2. Write acceptance criteria with IDs in the existing style, for example `AC-RES-03`. Each must be testable and observable, and at least one must cover a failure path.
3. Run the checklist's agent test on your slice: could an agent build this without asking a question, and would the spec tell it that it was wrong?

Done when your slice passes section A of the checklist.

<details>
<summary>Hints</summary>

- A good as_of criterion names the date it resolves by and what happens across a renewal and after portability.

</details>

### 4. Plan review and implement: drive T2 through Claude Code

1. Start Claude Code in plan mode in your workspace:

   ```bash
   claude --permission-mode plan
   ```

2. Give it T2 and your spec slice. Read the plan it proposes against the plan-review checklist before you approve it. Reject a plan that resolves by "latest version".
3. Let it implement. Then run the acceptance tests:

   ```bash
   uv run --frozen python -m pytest tests/acceptance -q
   make spec          # lists every acceptance criterion with no test
   ```

   Mark each test with its spec line, in the form `@pytest.mark.spec("AC-RES-03")`.

### 5. Invariants and verify

1. Write the INV-3 assertion in `tests/properties/test_inv3_endorsement_timing.py`. Its Hypothesis strategy is written for you and the test carries a skip mark: write what must hold, then remove the skip mark. The five invariants:
   - INV-1 payable is never more than billed.
   - INV-2 payable never rises when sum insured falls.
   - INV-3 publishing an endorsement never changes a decision for a policy term that started before the endorsement's effective date.
   - INV-4 re-ingesting identical wording content is a no-op.
   - INV-5 adding an exempt line item of amount x raises the pre-co-pay payable by exactly x, up to the sum insured or a lower per-condition limit.
2. Run them:

   ```bash
   uv run --frozen python -m pytest tests/properties -q
   ```

3. If an invariant fails, read the falsifying example Hypothesis prints. It is already shrunk to a minimal case. Find the spec line it breaks, fix the code (or the spec, then the code), and rerun.

Done when the acceptance tests for T2 pass, `make spec` lists none of your criteria, INV-3 passes, and `make scorecard` shows spec-line coverage, acceptance tests and property tests green for your scope.

<details>
<summary>Hints</summary>

- If INV-3 fails with a policy issued one day before an endorsement, your resolver is applying an endorsement to a term that started before it.
- Sorting endorsements by date is not enough: it still applies an endorsement from the middle of a term.
- The rule: a policy term is governed by the wording version in force at that term's start (issue or renewal). Insurer endorsements apply from the next term starting on or after their effective date.

</details>

## Recap

- A spec is ready when an agent could build from it without asking a question, and the tests would tell it when it is wrong.
- Review the plan before the code. The flawed plan was implemented faithfully; the defect was in the plan.
- Invariants catch what example tests miss, and Hypothesis shrinks the failure to a case you can read.
- Money comes from the rules engine, and stored wordings never change (ADR 0001, ADR 0002).

Fell behind? Commit what you have in your workspace and start the next section's lab; it starts from the finished state of this one.

## Next

[Section 2: CLAUDE.md, skills, hooks and MCP](../02-claude-md-skills-hooks-mcp/)
