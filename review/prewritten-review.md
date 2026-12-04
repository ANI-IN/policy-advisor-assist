# Review of the portability credit pull request: the pre-written review

The answer key for Section 4, in the finished repository (main) only. Compare it with your own review after 16:03 and score both with `review/rubric.md`. Line numbers are those in the pull request commit of `workspaces/04-lab`.

## Summary

The change adds `GET /policies/{policy_id}/portability-credit` and a module that reports, for each waiting period and the moratorium, whether earlier cover has served it. It credits the whole current sum insured from the start of the earlier cover, carries a `group_policy` option no route can reach, and lets any authenticated caller read any policy's report.

## 1. Findings

| # | File and line | What is wrong | Breaks | Checklist pass | Severity | Confidence |
|---|---|---|---|---|---|---|
| 1 | `src/policy_advisor/portability/credit.py` 99 to 109 and 118 to 123 | Credit is carried at the new sum insured. `slice_credits` makes one slice from 0 to `chain[0].sum_insured` (the current term) starting at the start of the earlier cover, and `ported_sum_insured` returns the same figure. The increase never serves its own waiting period. | `specs/spec.md` section 3, "Credits on migration and portability" (master circular paras 10(c), 11 and 12(d)); AC-CRD-03 | 1 | Block | Certain |
| 2 | `credit.py` 1 to 8, 94 to 97, 119 to 120 | The docstrings say credit is "carried over only up to the previous sum insured" and that `ported_sum_insured` is limited "as paras 10(c) and 12(d) require". No line applies a limit. | Pass 5: a promise with no code behind it | 5 | Fix before merge (goes with 1) | Certain |
| 3 | `src/policy_advisor/portability/api.py` 33 | The route depends on `get_caller`. Every other `/policies/{policy_id}` route (`get_policy`, `get_clauses` in `api/routes.py`) depends on `authorize_policy`, which runs the registered policy guards. Here no guard runs, so any caller with a valid token reads any policy's credit, prior insurer and prior policy reference. The docstring and the PR description say callers see "their own policies". | Pass 4 rule in `review/anti-slop-checklist.md`; AC-PRT-10 in the fixed spec | 4 | Block | Certain |
| 4 | `credit.py` 153 to 164 | `group_policy` is a keyword no route passes; the only caller is `test_group_policy_credit`. The code path it guards backdates cover to `policy.first_inception` at the current sum insured, a rule no spec line states. | Pass 2: code no route reaches; non-goal "no group policy" | 2 | Fix before merge (remove) | Certain |
| 5 | `tests/review/test_portability.py` 30 to 89 | The tests check existence, types and a 200: `is not None`, `>= 0`, `> 0`, `isinstance`, `"waiting_periods" in body`. None states the credit for a worked case, the due-date boundary or the sum-insured split. The test file passes against the wrong rule in finding 1 and would pass against the right one. | Pass 3; AC-CRD-03 has no test in this change | 3 | Block | Certain |
| 6 | PR description, "Tests" | "100% line coverage of the new module" is true and is not evidence: the mutation score of the same tests is 78.8% with 42 surviving mutants. | Pass 3, last item | 3 | Note | Certain |

Worked case for finding 1, from the corpus: P-2226 migrated from a 300,000 earlier cover (2020-08-01 to 2023-07-31) to 500,000 from 2023-08-01. On 2024-03-01 the PR reports `ported_sum_insured` 500,000, `fresh_sum_insured` 0, and credits 500,000 for every waiting period. The spec gives `ported_sum_insured` 300,000 and `fresh_sum_insured` 200,000; for the 24-month waiting period (Excl02) the first 300,000 was served on 2022-08-01 and the 200,000 increase is served on 2025-08-01, so the credit on 2024-03-01 is 300,000, not 500,000. A claim of 450,000 for an Excl02 condition on that date is covered in full by the PR's numbers and up to 300,000 by the rule.

Reproduce finding 3: register a policy guard that refuses every call, then call both routes with the same customer token. `GET /policies/P-2226` answers 403; `GET /policies/P-2226/portability-credit?as_of=2024-03-01` answers 200 and the guard never runs. `tests/review/test_portability_api.py::test_the_route_runs_the_registered_policy_guards` in this workspace is that check.

## 2. Mutation testing

Measured with mutmut 3.10.0 in the `python:3.12-slim` container on the build machine, on `src/policy_advisor/portability/credit.py` with the tests in `tests/review`. Score = killed / (killed + survived + no tests); no run had a mutant without tests.

| Test set | Line coverage of the new code | Mutation score | Survivors |
|---|---|---|---|
| The PR's tests, on the PR's code | 100% of statements and branches | 78.8% (156 of 198) | 42 |
| The PR's tests, on the corrected code (group test removed) | 100% | 80.4% (156 of 194) | 38 |
| Hardened: the PR's tests plus the two invariants (AC-PRT-07, AC-PRT-08) and two targeted tests, on the corrected code | 100% | 88.7% (172 of 194) | 22 |

The "after add more tests" row is measured at the dry-run, on the pinned Claude Code version.

Survivors grouped by the behaviour no test checked (PR tests on the corrected code):

| Behaviour no test checked | Survivors in the group | Test that kills them |
|---|---|---|
| The sum-insured limit: which part of the sum insured carries credit | `ported_sum_insured`: `start < first_term_start` to `<=`, `default=0` to `default=1`; `portability_credit`: `fresh_sum_insured = term.sum_insured + ported`; `slice_credits`: `lower = 0` to `lower = 1`; `counted` with `<=` | `test_credit_stops_at_the_previous_sum_insured` (AC-PRT-01) and the invariants in `test_portability_properties.py` |
| The day a waiting period is served | `slice_credits`: `served = as_of > served_on` | `test_a_waiting_period_is_served_on_its_due_date_and_not_before` (AC-PRT-02) |
| Whole calendar months of earlier cover | 9 mutants in `months_between` | `test_months_between` and `test_ported_months_are_whole_calendar_months` (AC-PRT-05) |
| Citations, the continuity clause and what the report echoes | 14 mutants on `continuity`, `prior_cover`, the moratorium condition and the moratorium's code and scope | `test_every_period_cites_its_clause_at_the_version_in_force` and `test_a_wording_without_continuity_or_moratorium_clauses_reports_none` (AC-PRT-06) |

On the PR's own code the same two groups survive in a different form: `ported_sum_insured` returning `chain[1].sum_insured` instead of `chain[0].sum_insured` survives, and so does `served = as_of > served_on`. A test suite that lets the earlier cover's sum insured and the new one swap places has never stated which one the rule uses.

## 3. Gate or human

| # | Finding | Could a gate catch it? Which one, and with what change? | Or only a human? Why? |
|---|---|---|---|
| 1 | Credit at the new sum insured | Yes from now on: the invariant AC-PRT-08 (ported credit never exceeds the earlier sum insured) and AC-PRT-07 (the report credits what the engine credits) fail on the PR's code, in `make test`. | The first time, a human: the PR's tests encoded the wrong rule and passed. |
| 2 | Docstrings citing a limit that is not there | No gate reads a docstring against the code. | Human. The checklist's pass 5 is the control. |
| 3 | `get_caller` instead of `authorize_policy` | Yes: `make xcustomer` (Section 5) with a row for the new route, and AC-PRT-10's test that a refusing guard turns the answer into 403. | The first time, a human comparing the route with its siblings. |
| 4 | Unreachable `group_policy` | Partly: `make review-coverage` run on the API tests alone leaves line 164 uncovered. No standard gate fails on it. | Human: deciding that a feature should not exist is a review decision. |
| 5 | Tests that check nothing | Yes: `make mutate-changed` and the scorecard row `make mutate-check` (threshold in `mutation/mutmut.cfg`). | The gate finds the survivors; a human groups them into missing behaviours. |

## 4. Claims in the PR description checked

| Claim | Holds? | Evidence |
|---|---|---|
| Credit follows paras 10(c), 11 and 12(d), "only up to the previous sum insured" | Does not hold | Finding 1 and the P-2226 case |
| Group policies are supported | Does not hold for any caller | Finding 4: no route passes the flag, and no spec line defines the rule |
| New endpoint, `openapi/v1.yaml` unchanged | Holds | Registered through the extension registry; `make contract` passes |
| "Advisors and customers see the credit on their own policies" | Does not hold | Finding 3 |
| 100% line coverage of the new module | Holds, and says little | Section 2 |
| `make test`, `make lint`, `make typecheck`, `make contract` pass | Holds | They pass with the pull request applied; none of them checks the rule or the access |
| No new dependencies | Holds | `uv.lock` unchanged |

## 5. Verdict

Request changes. Fix in this order: finding 3 (any caller reads any policy), finding 1 with its docstrings (finding 2), finding 5 (state the credit for worked cases, the due-date boundary and the sum-insured split, and add the two invariants), then remove `group_policy` (finding 4). The Section 5 lab workspace (`make lab SECTION=05`) starts from the code after these fixes, except the entitlement guard itself, which Section 5 registers.
