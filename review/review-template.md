# Review of the portability credit pull request

Reviewer: ______________________ Change reviewed: the pull request commit in `workspaces/04-lab`, against the `start` tag

Copy this file into your workspace as `review/my-review.md` and fill it in.

## 1. Findings (15:23 to 15:38)

One row per finding. "Breaks" is the spec line (`AC-...`), invariant (`INV-...`), rule in `specs/spec.md` section 3, or `CLAUDE.md` convention. Checklist pass is 1 to 6 from `review/anti-slop-checklist.md`.

| # | File and line | What is wrong | Breaks | Checklist pass | Severity (block, fix before merge, note) |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |
| 4 | | | | | |
| 5 | | | | | |

## 2. Mutation testing (15:38 to 15:53)

| Test set | Line coverage of the new code (`make review-coverage`) | Mutation score (`make mutate-changed`) | Survivors |
|---|---|---|---|
| The PR's tests | | | |
| After "add more tests" (Claude Code) | | | |
| Hardened: invariants plus two targeted tests | | | |

Survivors grouped by the behaviour no test checked:

| Behaviour no test checked | Survivors in the group | Test you added |
|---|---|---|
| | | |
| | | |

ADR 0007 timing:

| Run | Wall-clock time | Mutation score |
|---|---|---|
| `make mutate` (rules package and portability module) | | |
| `make mutate-changed` (changed modules only) | | |

## 3. Gate or human (fill after the mutation run)

Copy each finding from section 1 into `review/ledger.md` and say what could have caught it.

## 4. Three reviews compared (15:53 to 16:03)

| Finding | Writer's self-review | Separate reviewer session | My review |
|---|---|---|---|
| | | | |
| | | | |

Which findings did only one of the three catch? Did the reviewer session report anything that was wrong?

## 5. Verdict

Approve, request changes, or reject, with one sentence why.
