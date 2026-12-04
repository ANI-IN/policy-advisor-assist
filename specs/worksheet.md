# Worksheet: Section 1, spec-driven development

Keep this open beside the editor. Write in it; it is yours.

## 1. Read the PRD (5 minutes)

Open [prd.md](prd.md). Write down three questions the PRD does not answer that would change a payable amount.

1.
2.
3.

## 2. Flawed-plan drill (10 minutes)

Open [drill/flawed-plan.md](drill/flawed-plan.md). Review it against section B of [checklist.md](checklist.md).

| Plan step | Checklist item it fails | PRD line that let it through |
|---|---|---|
| | | |
| | | |

Approve or reject? Why, in one sentence:

## 3. Write your spec slices (10 minutes)

Copy [spec-template.md](spec-template.md) into `specs/spec.md` and write two slices: as-of resolution (`GET /policies/{policy_id}/clauses`) and coverage evaluation (`POST /coverage/evaluate`). Give every criterion an ID. Run section A of the checklist.

## 4. Split into tickets (5 minutes)

| Ticket | Scope | Files it owns | Criterion IDs |
|---|---|---|---|
| T1 | Ingestion | `store/repository.py` | AC-ING-... |
| T2 | As-of resolution | `resolve/resolver.py` | AC-RES-... |
| T3 | Rules engine | `rules/` | AC-EVA-..., AC-CRD-... |
| T4 | Audit record and problem details | `api/service.py`, `api/problems.py` | AC-AUD-..., AC-API-... |

Check: does any file appear in two tickets? If so, move the seam.

## 5. Drive T2 through Claude Code (25 minutes)

- [ ] Plan mode first. Review the plan with section B of the checklist before you approve it.
- [ ] Implement `resolve_clauses` in `src/policy_advisor/resolve/resolver.py`.
- [ ] Write the assertion in `tests/properties/test_inv3_endorsement_timing.py`. The strategy is given.
- [ ] `make test` and `make spec`.

When a property fails, write down the shrunk counterexample before you change any code:

| Counterexample (dates, amounts) | Spec line it breaks | Fix: spec first, then code |
|---|---|---|
| | | |

## 6. Debrief

One sentence each:

- The PRD line that caused the failure:
- The spec line that fixed it:
- Why the example tests passed and the property did not:
