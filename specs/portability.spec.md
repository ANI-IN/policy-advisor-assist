# Spec: portability credit (Section 4)

Extends [spec.md](spec.md). The rule is the one in spec.md section 3, "Credits on migration and portability": accrued waiting-period credit carries over up to the previous sum insured, and any increase in sum insured serves fresh waiting periods (master circular paras 10(c), 11 and 12(d); the split by sum-insured slice is our reading, stated in wording clauses 6.3 and 6.4). The engine already applies it when it decides a claim (AC-CRD-03). This feature shows the same credit to an advisor before a claim exists.

## Interface

| Endpoint | Purpose |
|---|---|
| `GET /policies/{policy_id}/portability-credit?as_of=` | Credit carried from earlier cover for the term in force on `as_of`, per waiting period and per sum-insured slice. |

The route is a child of `/policies/{policy_id}`, so the policy guards registered by later sections run before it answers. It is added through the extension registry (`policy_advisor.portability.api`), so `openapi/v1.yaml` does not change.

## Acceptance criteria

- **AC-PRT-01** Credit from portability or migration counts only up to the earlier cover's sum insured. With prior cover of 300,000 and a new sum insured of 500,000, a served waiting period credits 300,000 (`ported_sum_insured`), and the 200,000 increase (`fresh_sum_insured`) serves its own waiting period from the policy's first term.
- **AC-PRT-02** A waiting period is served on its due date and not the day before: `months` later on the same calendar day (the 31st clamps to the end of a shorter month), or `days` later.
- **AC-PRT-03** A late renewal breaks continuity: earlier cover no longer counts, `prior_cover_counted` is false, `prior_cover` is empty, and `ported_sum_insured` and `ported_months` are 0.
- **AC-PRT-04** When the sum insured fell after porting, credit is limited by the lowest sum insured held since the earlier cover began, not by the earlier cover's own sum insured.
- **AC-PRT-05** `ported_months` counts whole calendar months of earlier cover before the first term.
- **AC-PRT-06** Every waiting period, and the moratorium, cites its clause at the version in force, and the report cites the continuity-credit clause.
- **AC-PRT-07** For every policy and date, the credited sum insured of each waiting period equals the credit the rules engine applies (`rules.credits.credited_sum_insured`), and the slices cover the term's sum insured from 0 without gaps.
- **AC-PRT-08** `ported_sum_insured` never exceeds the earlier cover's sum insured or the term's sum insured.
- **AC-PRT-09** `as_of` is required (422 `validation-error`); an unknown policy is 404 `policy-not-found`; a date outside cover is 422 `policy-not-in-force`; no token is 401.
- **AC-PRT-10** The route runs the registered policy guards before it answers: a guard that raises `Forbidden` turns the response into 403 `forbidden`.

## Non-goals

- Deciding a claim. `POST /coverage/evaluate` decides; this endpoint only reports credit.
- Group-policy credit. No synthetic wording has a group policy and no route accepts one.
- Entitlement. Section 5 registers the guard that limits a caller to their own policies (AC-PRT-10 only checks that the route runs it).
