# Gate or human: the defect ledger

For each finding, decide whether an automated gate in this repository could have stopped it before review, and which one. A finding only a person can catch is the reason review exists; a finding a gate could catch is a gate to add, so the next review does not spend time on it.

The gates in this repository, and what each one sees:

| Gate | Command | What it can catch |
|---|---|---|
| Lint | `make lint` | Style, unused names, some unsafe calls |
| Type check | `make typecheck` | Type mismatches, missing attributes |
| Tests | `make test` | Behaviour that an existing test asserts |
| Spec coverage | `make spec` | An acceptance criterion with no test |
| Contract | `make contract` | A change to the v1 OpenAPI contract |
| Mutation score | `make mutate-changed`, `make mutate-check` | Behaviour that no test checks (survivors) |
| Cross-customer matrix | `make xcustomer` (Section 5) | A route that answers a caller about a policy the caller does not hold |
| Coverage through the API | `make review-coverage` without the PR's direct unit tests | Code no route reaches |

| # | Finding | Could a gate catch it? Which one, and with what change? | Or only a human? Why? |
|---|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |

Rule of thumb: a wrong rule that the tests encode, a missing check that no test asks about, and a claim in a docstring are human findings the first time. Each one should leave a gate behind: a targeted test, an invariant, a matrix row, or a checklist line.
