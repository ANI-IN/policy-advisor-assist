# ADR 0001: Policy wordings are immutable versions with effective dates

- Status: accepted
- Section: 1, spec-driven development
- Code: `src/policy_advisor/store/`, `src/policy_advisor/resolve/`, `src/policy_advisor/domain/audit.py`

## Context

An insurer publishes a wording for a plan, then revises it and publishes endorsements against it. A coverage decision must be explainable months later: an audit record says which clauses the decision used, and replaying it must give the same answer. The spec's invariant INV-3 says that publishing an endorsement never changes a decision for a policy term that started before the endorsement's effective date.

## Options

| Option | What it gives | What it costs |
|---|---|---|
| Update clause rows in place | The simplest schema and queries; the table always holds "the" wording. | History is gone. A replayed decision reads today's text, so it can differ from the original and nothing can say why. INV-3 cannot hold. |
| Append-only versions with effective dates | Every version and endorsement is kept with its dates and a content hash. Resolution picks the version in force at the start of the term that contains the admission date. Re-ingesting identical content is a no-op (INV-4). | More rows, and every read has to name its date. The resolver carries the date rules. |
| Full event sourcing | Every change is an event; any past state can be rebuilt. | A projection layer, replay tooling and event versioning for a domain whose changes are already discrete versions. More machinery than the problem needs. |

## Decision

Wordings and endorsements are stored as immutable, append-only versions with `effective_from` and `effective_to`. Nothing updates or deletes a clause row. `POST /wordings` is idempotent on the content hash and commits a whole version in one transaction or not at all. Every audit record lists each clause it used with its version and content hash.

## Consequences

- Every query that reads clauses takes an `as_of` date. "The latest version" is never the default.
- `POST /audit/{decision_id}/replay` can say exactly which clause changed when a decision no longer reproduces.
- The store grows with every version. The synthetic corpus has 379 clauses across seven wording versions, plus six endorsements.

## Evidence in the lab

`make seed` stores a decision for policy P-2207 recorded on 1 September 2026. Posting `corpus/out/demo/endorsement_after_audit.json` then adds an endorsement effective 1 November 2026. Replaying the old decision on the versioned store matches; on the `mutable-store` demo (`make demo SECTION=01 NAME=mutable-store`), which updates rows in place, it does not. `make e2e` runs the versioned half of this check on the finished service and on every lab workspace from the end of Section 1 on. The facilitator shows both halves in the Section 1 debrief.
