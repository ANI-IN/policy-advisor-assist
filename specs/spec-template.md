# Spec slice: <feature>

> One page per slice. If it needs more, split the slice. Sections 5 and 6 are pre-filled for
> this service; edit them only if your slice changes them.

PRD: [prd.md](prd.md). Related ADRs: <ADR numbers>.

## 1. Context

One paragraph: what this slice builds, for whom, and which PRD line it answers.

## 2. Scope

Behaviour a caller can observe: endpoints, fields, outcomes, errors.

- <behaviour>
- <behaviour>

## 3. Acceptance criteria

Each criterion has an ID, is testable, and names an observable result (status code, field
value, problem type, log line). At least one covers a failure path.

- **AC-<AREA>-01** <observable behaviour>
- **AC-<AREA>-02** <observable behaviour>
- **AC-<AREA>-03** <failure path and the problem type returned>

## 4. Invariants

Properties that hold for every input, written so Hypothesis can check them.

- **INV-<n>** <property>

## 5. Constraints (pre-filled)

- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2; the same code on SQLite and Postgres 16.
- Stored wording versions and endorsements are append-only.
- The rules engine reads typed clause parameters only, never clause text.
- Amounts are whole rupees; every division rounds down.
- Errors are RFC 9457 problems with type `https://acceler.example/problems/<slug>`.
- Every POST accepts `Idempotency-Key` (IETF draft-09): same key and body replays, same key
  and a different body is 422.
- Synthetic data only; no claim notes in audit records.

## 6. Non-goals (pre-filled)

- Consuming the sum insured across several claims in one term.
- Concurrent requests with the same idempotency key in flight at once.
- Multi-year policy terms, cumulative bonus, restoration, deductibles.
- Real insurers, real wordings or real customer data.

## 7. Definition of done

- Every ID above has a test marked `@pytest.mark.spec("<ID>")`; `make spec` reports none missing.
- `make test`, `make lint`, `make typecheck` and `make contract` pass.
- New errors are documented problem types; new log events carry `request_id`.

## 8. Open questions

Anything you would otherwise have to guess. Tell the agent to stop and ask instead of choosing.
