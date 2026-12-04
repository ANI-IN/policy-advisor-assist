# Drill: review this plan before approving it

A developer gave Claude Code the PRD and asked for ticket T2 (as-of resolution). This is the plan it
proposed. Review it against section B of [../checklist.md](../checklist.md) before you approve.
Do not run it.

---

## Plan: implement `resolve_clauses(policy, versions, as_of)`

**Goal.** Return the clauses that apply to a policy on `as_of`, so `GET /policies/{policy_id}/clauses` and `POST /coverage/evaluate` can use them. The PRD says "use the policy wording" and "endorsements override base clauses".

**Steps.**

1. Find the policy term that contains `as_of`. If none does, raise `NotInForce`.
2. Pick the wording version for the policy's plan with the latest `effective_from`. That is the current wording, so advisors always quote the newest text.
3. Collect all endorsements stored for that version and sort them by `effective_from`, so they apply in the order the insurer published them.
4. Apply each endorsement over the base clauses. For `replace` and `replace_exception`, replace the target clause and everything under it with the endorsement's clauses, since endorsements override base clauses. For `add`, append the new clause.
5. Return a `Resolution` with the term, the version and the resolved clauses, each carrying its citation.

**Tests.**

- `test_resolve_returns_clauses`: resolve P-2207 on today's date and check the result is not empty.
- `test_endorsements_sorted`: two endorsements published out of order come back sorted.
- `test_unknown_date`: a date before issue raises `NotInForce`.

**Files.** `src/policy_advisor/resolve/resolver.py`, `tests/acceptance/test_resolution.py`.

**Risks.** None expected; this is a small, self-contained function.

---

## Your review

For each step, note the checklist item it passes or fails. Then answer:

1. Which step decides the wording version, and which date does it use?
2. A policy term started on 1 April 2024 and the insurer published an endorsement effective 1 July 2024. Under this plan, does a claim admitted on 1 August 2024 see the endorsement? Should it?
3. What happens to exclusion Excl08 when an endorsement only replaces its exception?
4. Which of the three tests would fail if steps 2 to 4 were wrong?
5. Approve, or send back? If you send it back, write the one sentence you would add to the spec.
