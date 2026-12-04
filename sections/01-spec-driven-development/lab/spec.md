# Spec: clause store and coverage decision service

PRD: [prd.md](prd.md). Decisions: ADR 0001 (immutable, versioned wordings) and ADR 0002 (a deterministic engine decides money; a language model only explains). Template: [spec-template.md](spec-template.md). Checklist: [checklist.md](checklist.md).

Write each acceptance criterion as a list item that starts with its bold ID, for example `- **AC-RES-01** ...`. Mark its test with `@pytest.mark.spec("AC-RES-01")`. `make spec` lists every ID here that no test claims.

## 1. Context

Advisors need a cited coverage answer for a synthetic health policy and an itemised claim. This service stores insurer wordings as versioned clause trees, resolves which clauses governed a policy on a date, decides coverage and the payable amount with a rules engine that reads only typed clause parameters, and records every decision for replay.

## 2. Slice: as-of resolution (`GET /policies/{policy_id}/clauses?as_of=`)

Scope:

Acceptance criteria:

## 3. Slice: coverage evaluation (`POST /coverage/evaluate`)

Scope:

Acceptance criteria:

## 4. Invariants

The five invariants for this service, as plain statements. Turn each into a bold-ID list item (`- **INV-1** ...`) once you agree with its wording; the property tests already carry these IDs.

1. INV-1: payable is never more than billed.
2. INV-2: payable never rises when sum insured falls.
3. INV-3: publishing an endorsement never changes a decision for a policy term that started before the endorsement's effective date.
4. INV-4: re-ingesting identical wording content is a no-op.
5. INV-5: adding an exempt line item of amount x raises the pre-co-pay payable by exactly x, up to the sum insured.

## 5. Tickets

| Ticket | Scope | Files it owns | Criterion IDs |
|---|---|---|---|
| T1 | Ingestion (`POST /wordings`) | | |
| T2 | As-of resolution | | |
| T3 | Rules engine | | |
| T4 | Audit record and problem details | | |

## 6. Constraints

- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2; the same code on SQLite and Postgres 16.
- Stored wording versions and endorsements are append-only.
- The rules engine reads typed clause parameters only, never clause text.
- Amounts are whole rupees; every division rounds down.
- Errors are RFC 9457 problems with type `https://acceler.example/problems/<slug>`.
- Every POST accepts `Idempotency-Key` (IETF draft-09): same key and body replays, same key and a different body is 422.
- Synthetic data only; no claim notes in audit records.

## 7. Non-goals

- Consuming the sum insured across several claims in one term.
- Concurrent requests with the same idempotency key in flight at once.
- Multi-year policy terms, cumulative bonus, restoration, deductibles.
- Real insurers, real wordings or real customer data.

## 8. Definition of done

- Every ID in this file has a test marked with it; `make spec` reports none missing.
- `make test`, `make lint`, `make typecheck` and `make contract` pass.
