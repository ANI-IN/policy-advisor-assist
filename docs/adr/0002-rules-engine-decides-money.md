# ADR 0002: A deterministic rules engine decides coverage and money; the LLM only explains

- Status: accepted
- Section: 1, spec-driven development (reused in Section 3 and as a Section 5 security control)
- Code: `src/policy_advisor/rules/`, `POST /coverage/evaluate`

## Context

A coverage decision combines waiting periods, credits carried across renewal and portability, sub-limits, co-pay and proportionate deduction. Each rule is written in the wording as numbers and conditions. Advisors also want to ask questions in plain language, which needs a language model. The question is which component is allowed to produce the decision and the payable amount.

## Options

| Option | What it gives | What it costs |
|---|---|---|
| The LLM decides from retrieved clauses | One component; handles any phrasing. | Arithmetic and rule order are left to a model. The same claim can get different answers, and the answer cannot be replayed or tested exactly. |
| The LLM decides with a calculator tool | Arithmetic is exact. | The model still chooses which rules apply and in what order. Errors move from arithmetic to rule selection, where they are harder to see. |
| A rules engine decides; the LLM explains | Decisions are deterministic, testable with example and property tests, and replayable from the audit record. Every reason cites a clause and its version. | The rules must be written as code and kept in step with the wordings. Questions the engine cannot answer get "insufficient information" rather than a guess. |

## Decision

`policy_advisor.rules.evaluate` decides the outcome (`covered`, `covered_with_limits`, `not_covered`, `insufficient_information`), the payable amount and the reasons. Amounts are whole rupees and every division rounds down. The advisor (`POST /advisor/ask`, Section 3) never computes an amount: a money question is routed to `POST /coverage/evaluate`, and the answer carries the engine's figure.

## Consequences

- The engine is covered by acceptance tests and the invariants INV-1, INV-2 and INV-5; Section 4 measures those tests with mutation testing.
- In Section 5 this decision becomes a security control: text inside a retrieved document cannot change a payable amount, because the model never produces one.
- Some questions an LLM could answer loosely are answered "insufficient information" instead.

## Evidence in the lab

The same 30 synthetic claims are sent to an LLM given the wording and to the engine, and the disagreements with the wording are counted for each. The LLM count needs a live model and is measured at the dry-run; it is not quoted before then. `make e2e` checks on the finished service and on every lab workspace that the advisor's amount for a claim equals the engine's.
