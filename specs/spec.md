# Spec: clause store and coverage decision service

PRD: [prd.md](prd.md). Decisions: ADR 0001 (immutable, versioned wordings) and ADR 0002 (a deterministic engine decides money; a language model only explains). Contract: [../openapi/v1.yaml](../openapi/v1.yaml).

Each acceptance criterion has an ID. Its test carries `@pytest.mark.spec("<ID>")`, and `make spec` lists every ID in this file that no test claims.

## 1. Context

Advisors need a cited coverage answer for a synthetic health policy and an itemised claim. This service stores insurer wordings as versioned clause trees, resolves which clauses governed a policy on a date, decides coverage and the payable amount with a rules engine that reads only typed clause parameters, and records every decision for replay. Later sections add an advisor endpoint, an MCP server, portability and security controls through extension points, without changing this contract.

## 2. Scope

- `POST /wordings`: ingest a wording version with its clause tree and endorsements.
- `GET /policies/{policy_id}` and `GET /policies/{policy_id}/clauses?as_of=`: a policy, and the clauses in force for it on a date.
- `POST /coverage/evaluate`: outcome, amounts and cited reasons for a claim.
- `GET /audit/{decision_id}` and `POST /audit/{decision_id}/replay`: the audit record, and a re-run of the decision from the stored clause versions.
- `/healthz`, `/readyz`, problem details, idempotency keys, bearer-token callers, JSON logs with request ids.

## 3. Rules and where they come from

The rules engine implements the synthetic wordings. The synthetic wordings follow the structure and limits in IRDAI material so the lab teaches the real shape of the problem. Where IRDAI is silent, the rule is ours and the wording says so.

| Rule | What the synthetic wording says | Regulatory basis | Source status |
|---|---|---|---|
| Initial waiting period | 30 days from first inception, except accidents. Code Excl03. | IRDAI standardisation of exclusions, 2019. | Secondary, in the Sources doc section 6. |
| Specific-disease and pre-existing waiting periods | 24 and 36 months of continuous cover on Alder plans; 36 and 36 on Teak. | Pre-existing disease waiting capped at 36 months from 1 April 2024; specified-disease waiting up to 36 months. | Primary page plus press, in the Sources doc section 6. |
| Credits on renewal | Renewal within the grace period keeps all accrued waiting-period and moratorium credit. | Master circular 29 May 2024, para 8(b). Coverage during the grace period applies only where premium is paid in instalments, para 9. | Primary text read. |
| Credits on migration and portability | Accrued waiting-period credit carries over up to the previous sum insured. Any increase in sum insured serves fresh waiting periods. | Master circular paras 11 and 12(d): credits transfer "to the extent of the Sum Insured". Para 10(c): the insurer may underwrite only the increased sum insured. | Primary text read. The split of waiting periods by sum-insured slice is our reading of 10(c) and 12(d), stated as the wording's rule. |
| Moratorium | 60 months of continuous cover, counting ported and migrated credit. | Master circular para 13 and its note. | Primary text read. |
| Which terms apply | A policy term is governed by the wording version in force at that term's start (issue or renewal). Insurer endorsements apply from the next term starting on or after their effective date. | Multi-year policies continue on agreed terms for the whole term (Chapter II D.II.6); revised products keep accrued waiting-period and moratorium credit (Chapter I, effective date). | Primary text read. The term-start rule for one-year policies is our design and is written into the wording. |
| Room rent and ICU sub-limits | Alder Basic: room rent up to 2% of sum insured, capped at ₹5,000 a day; ICU up to 5%, capped at ₹10,000 a day; 5% co-pay on every claim. | Mirrors the Arogya Sanjeevani standard product. | Primary FAQ, in the Sources doc section 6. |
| Proportionate deduction | Applies only when the hospital bills by room category. Applies only to the defined associated medical expenses. Never to pharmacy and consumables, implants and medical devices, diagnostics, or ICU charges. | IRDAI norms on proportionate deductions, 2020: the policy must define associated medical expenses; pharmacy, implants and medical devices, and diagnostics may not be in that definition; no deduction where the hospital does not bill by room category; none on ICU charges. | Draft text read (17 March 2020); final circular of 11 June 2020 from press. The 2024 master circular has no paragraph on this and supersedes the circulars listed in its Annexure 6, which were not read. Status after May 2024 must be confirmed before delivery. The lab does not depend on it: the rule is in the synthetic wording's own definition. |
| Endorsement precedence | An endorsement that replaces an exclusion's exception leaves the exclusion in force and changes only the exception. | None found. No IRDAI source on endorsement structure was found. | Our rule, stated in the wording (clause 6.2 of every synthetic wording). |

Order of evaluation (the first rule that ends the claim stops evaluation): grace gap; missing condition category; exclusions and their exceptions; waiting periods credited by sum-insured slice; alleged non-disclosure and the moratorium; missing billing practice when it matters; room and ICU limits and proportionate deduction; per-condition limits and the sum insured available; co-pay. Amounts are whole rupees and every division rounds down.

## 4. Acceptance criteria

### Ingestion (ticket T1)

- **AC-ING-01** `POST /wordings` stores a new version and returns 201 with `wording_id` (`<plan>@<version>`) and a SHA-256 content hash.
- **AC-ING-02** Posting identical content again returns 200 with `created: false` and writes nothing.
- **AC-ING-03** Different content under a stored `wording_id` returns 409 `wording-version-conflict`; the stored version is unchanged.
- **AC-ING-04** A document with one invalid endorsement returns 422 `invalid-endorsement` and stores nothing from that document: one transaction, all or nothing.
- **AC-ING-05** Re-posting a stored version with one new endorsement appends that endorsement and changes no stored row.
- **AC-ING-06** A malformed clause tree (duplicate id, unknown parent, a clause id from another plan, a rule on the wrong clause kind) returns 422 `validation-error` and stores nothing.
- **AC-ING-07** A new version must take effect after the latest stored version of its plan; otherwise 409 `version-out-of-order`.

### As-of resolution (ticket T2)

- **AC-RES-01** `as_of` is required; without it the response is 422 `validation-error`.
- **AC-RES-02** The clauses come from the wording version in force on the start date of the policy term that contains `as_of`, not the latest version and not the version in force on `as_of`.
- **AC-RES-03** An endorsement applies to a term only if its effective date is on or before the term's start date. An endorsement published mid-term applies from the next term.
- **AC-RES-04** Applicable endorsements apply in effective-date order; the endorsement id breaks ties.
- **AC-RES-05** An endorsement that replaces an exclusion's exception replaces only the exception; the exclusion stays in force with its own citation.
- **AC-RES-06** A date between a term's end and a renewal made within the grace period resolves to the earlier term and is flagged `in_grace_gap`. A renewal is within the grace period only if the gap is no longer than the governing wording's grace-period clause (`days`), and a renewal's label matches its gap: `on_time` starts the day after the previous term ends, `grace` and `late` start later.
- **AC-RES-07** A date outside every term and grace gap returns 422 `policy-not-in-force`, including a date in a gap longer than the grace period before a renewal marked `grace`.
- **AC-RES-08** An unknown policy returns 404 `policy-not-found`.
- **AC-RES-09** Every resolved clause carries its citation: `clause_id`, `version`, `wording_id`, and `endorsement_id` when an endorsement supplied it.

### Coverage evaluation (ticket T3)

- **AC-EVA-01** A decision has an outcome (`covered`, `covered_with_limits`, `not_covered`, `insufficient_information`), `billed`, `claim_limit`, `pre_copay_payable`, `payable`, a `decision_id`, and reasons; every reason cites a clause id and version.
- **AC-EVA-02** Within 30 days of first inception a non-accident claim is `not_covered` citing the initial waiting period; an accident is covered and cites the accident exception.
- **AC-EVA-03** A specified disease is `not_covered` until 24 months of continuous cover on Alder plans and 36 months on Teak.
- **AC-EVA-04** A declared pre-existing condition is `not_covered` until 36 months of continuous cover.
- **AC-EVA-05** An excluded condition is `not_covered` citing the exclusion, unless an exception under that exclusion lists the condition, in which case the reason cites the exception.
- **AC-EVA-06** Room charges are paid up to the daily room limit times the days in hospital, citing the room limit.
- **AC-EVA-07** ICU charges are paid up to the daily ICU limit times the ICU days, citing the ICU limit, and are never deducted proportionately.
- **AC-EVA-08** When the room tariff is above the eligible limit and the hospital bills by room category, only lines in the wording's definition of associated medical expenses are paid in the ratio eligible limit / tariff. Pharmacy and consumables, implants and devices, and diagnostics are paid in full. A definition that lists one of them (or ICU) is rejected, and the engine never deducts them whatever a stored definition lists.
- **AC-EVA-09** When the hospital bills uniformly, no proportionate deduction applies; the reason `no_proportionate_deduction` cites the deduction clause.
- **AC-EVA-10** A per-condition limit caps the claim at the amount of the version that governs the term, and the reason cites that clause and version.
- **AC-EVA-11** Co-pay applies last: `payable = pre_copay_payable * (100 - percent) // 100`, citing the co-pay clause. No co-pay clause, no co-pay.
- **AC-EVA-12** A missing condition category, or a missing billing practice when the room is above its limit, gives `insufficient_information`, lists the missing field, pays 0 and cites the clause that needs the fact.
- **AC-EVA-13** An admission in a grace gap is `not_covered` citing the grace-period clause, except when premiums are paid in instalments. Under a wording with no grace-period clause it is `not_covered` with a `grace_period` reason citing the term's benefit clause.
- **AC-EVA-14** An invalid claim (amount below 1, ICU lines without ICU days, zero days, unknown room category) returns 422 `validation-error` with field errors.
- **AC-EVA-15** A claim admitted outside cover returns 422 `policy-not-in-force`.

### Credits across renewal, migration and portability

- **AC-CRD-01** A renewal within the grace period keeps accrued waiting-period credit.
- **AC-CRD-02** A late renewal (after the grace period) breaks continuity; waiting periods restart from the late term's start.
- **AC-CRD-03** Prior cover by portability or migration counts as continuous cover up to the previous sum insured; the amount above it serves fresh waiting periods (`waiting_period_partial` cites the continuity-credit clause).
- **AC-CRD-04** After 60 months of continuous cover, counting prior cover, alleged non-disclosure cannot reduce the claim (the moratorium); before 60 months the claim is `not_covered` citing the disclosure condition.
- **AC-CRD-05** Prior cover counts only as an unbroken run up to the policy's first term: a gap longer than the wording's grace period between a prior cover and the cover after it breaks continuity, and cover before the gap earns no credit (the engine and the portability report agree).

### Audit (ticket T4)

- **AC-AUD-01** Every evaluation writes an audit record: claim inputs, the clause versions used with their content hashes, the rule trace and the decision, under the returned `decision_id`.
- **AC-AUD-02** Claim notes, which may hold personal data, never reach the audit record.
- **AC-AUD-03** Replay re-runs the decision from the stored clause versions and matches, even after later versions and endorsements are stored.
- **AC-AUD-04** An unknown decision id returns 404 `decision-not-found`.
- **AC-AUD-05** Audit redactors registered by extensions run before the record is stored. They may change free text only (line-item descriptions, reason messages, the trace); claim fields the engine reads, the decision id, the resolution and the clause fingerprints are kept as decided.
- **AC-AUD-06** If stored clauses no longer reproduce a decision, replay returns `matches: false`, the fields that differ and the clauses whose content hash changed.
- **AC-AUD-07** Replay tolerates a line-item description that redaction made longer than 200 characters (the engine never reads descriptions). A stored claim that no longer validates returns 422 `audit-not-replayable`, never 500.

### API behaviour

- **AC-API-01** Every error is an RFC 9457 problem (`application/problem+json`) with `type` `https://acceler.example/problems/<slug>`, `title`, `status`, `detail`, `instance` and `request_id`.
- **AC-API-02** A POST repeated with the same `Idempotency-Key` and the same JSON body (key order ignored) from the same caller returns the stored response with `Idempotent-Replayed: true` and does no new work.
- **AC-API-03** The same key with a different body returns 422 `idempotency-key-reuse`; a key longer than 255 characters returns 400 `invalid-idempotency-key`.
- **AC-API-04** A request without a valid bearer token returns 401 `unauthorized` with `WWW-Authenticate: Bearer`; `/healthz` needs no token.
- **AC-API-05** Every response carries `X-Request-ID` (the caller's, if it matches `[A-Za-z0-9._-]{1,64}`, otherwise a new one) and every log line for the request carries the same id.
- **AC-API-06** `/healthz` returns 200 while the process runs; `/readyz` returns 200 only when the database and every registered readiness check pass, otherwise 503 with each check's result.
- **AC-API-07** Registered policy guards run before any route reads one policy's data: the policy, its clauses, an evaluation for it, its audit records and their replay. A guard that raises `Forbidden` produces 403, except on the audit routes, where a denied decision answers the same 404 `decision-not-found` as an unknown one, so the routes do not reveal which decision ids exist.
- **AC-API-08** Only publisher callers may ingest wordings; advisors and customers get 403. Advisors keep every read and evaluation.
- **AC-API-09** Extension modules that exist are registered at startup; missing ones are skipped.
- **AC-API-10** Of several concurrent requests with one `Idempotency-Key`, exactly one runs: the key is claimed with a pending row before the request runs, and the others get the stored response or 409 `idempotency-request-in-progress` while it runs. A non-2xx response releases the key. A replayed response runs the policy guards again first. Keys expire after `PA_IDEMPOTENCY_TTL_SECONDS` (default 86400).

### Contract

- **AC-CON-01** `openapi/v1.yaml` is generated from the code and committed; a test fails when they differ.
- **AC-CON-02** Extensions may add paths and schemas but leave every v1 operation and schema unchanged.
- **AC-CON-03** Every endpoint in the interface table below is in the contract.
- **AC-CON-04** Every POST documents `Idempotency-Key`, and every 4xx or 5xx response is documented as `application/problem+json`.

## 5. Invariants (Hypothesis properties)

- **INV-1** Payable is never more than billed.
- **INV-2** Payable never rises when sum insured falls.
- **INV-3** Publishing an endorsement never changes a decision for a policy term that started before the endorsement's effective date.
- **INV-4** Re-ingesting identical wording content is a no-op.
- **INV-5** Adding an exempt line item of amount x raises the pre-co-pay payable by exactly x, up to the sum insured (or a lower per-condition limit).

CI runs them with the `ci` profile (derandomised, 100 examples each) so runs repeat exactly.

## 6. Interfaces

| Endpoint | Purpose |
|---|---|
| `POST /wordings` | Ingest a wording version and its endorsements (publishers only). |
| `GET /policies/{policy_id}` | The policy with its terms and prior cover. |
| `GET /policies/{policy_id}/clauses` | Clauses in force for the policy on `as_of`, with citations. |
| `POST /coverage/evaluate` | Decide coverage and payable amount for a claim. |
| `GET /audit/{decision_id}` | The audit record of one decision. |
| `POST /audit/{decision_id}/replay` | Re-run a recorded decision and compare. |
| `GET /healthz` | Liveness. |
| `GET /readyz` | Readiness with named checks. |

Idempotency-Key is an IETF working-group draft (draft-ietf-httpapi-idempotency-key-header, draft-09), not an RFC. This service relies only on the behaviour pinned in AC-API-02 and AC-API-03. Stored responses are scoped to caller, method and path; only 2xx responses are stored, and they expire after `PA_IDEMPOTENCY_TTL_SECONDS`.

Callers send `Authorization: Bearer <token>`. Tokens are synthetic and listed in `corpus/out/callers.json`. Caller kinds: `advisor` (reads and evaluations for the advisor's book), `customer` (the same for the customer's own policies) and `publisher` (publishes wordings, reads no policy).

## 7. Constraints

- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2. The same models run on SQLite (default, file under `var/`) and Postgres 16 (Docker Compose).
- Stored wording versions and endorsements are append-only. Nothing updates or deletes a clause row.
- The engine reads typed clause parameters only, never clause text.
- Amounts are whole rupees (integers); every division rounds down.
- Latency design targets on the lab VM with the seeded corpus: p95 under 200 ms for `/coverage/evaluate` and under 50 ms for `/policies/{id}/clauses`. Checked at the dry-run with `make perf`.
- Synthetic data only. Audit records hold no claim notes.

## 8. Non-goals

- Consuming the sum insured across several claims in one term. Each claim is decided against the full sum insured.
- Concurrent requests with the same idempotency key in flight at once. The second one may run before the first is stored.
- Multi-year policy terms. Every term is one year.
- Cumulative bonus, restoration of sum insured and deductibles.
- Reading clause text to make a decision.
- Real insurers, real wordings or real customer data.

## 9. Definition of done

- Every acceptance criterion and invariant above has a passing test that carries its ID; `make spec` reports none missing.
- `make test` passes on SQLite, and `make test-postgres` passes against Postgres in Docker Compose.
- `make lint` (ruff) and `make typecheck` (pyright) are clean.
- `make contract` passes: `openapi/v1.yaml` matches the code.
- New log events are JSON with `request_id`; new errors are problem types listed in the contract.
