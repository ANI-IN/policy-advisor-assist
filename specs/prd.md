# PRD: Clause store and coverage decisions for advisors

Owner: advisor desk product team. Status: approved for build. All insurers, plans, policies and people in this product's data are synthetic.

## Problem

Advisors answer the same question many times a day: "is this hospital stay covered, and how much will the insurer pay?" Today they search PDF wordings by hand. Answers differ between advisors, take 10 to 20 minutes, and cite no clause, so a customer who is told "covered" and later gets a partial payment has nothing to point to. When an insurer publishes an endorsement, advisors find out late and keep quoting the old text.

## Users

- Advisors, who quote cover to customers on the phone and by message.
- Claims support staff, who explain a decision after the event.
- Customers, later, through a self-service channel (not in this release).

## What we will build

1. A clause store. Insurers' wordings are loaded as numbered clauses with their version and effective dates. Endorsements are loaded too. Loading the same wording twice must not create duplicates.
2. A clause lookup. Given a policy and a date, return the clauses that apply. Use the policy wording.
3. A coverage decision. Given a policy and a claim (admission date, condition, room, days and an itemised bill), return covered, covered with limits, not covered, or "we need more information", the amount payable and the reasons. Every reason cites the clause it comes from.
4. An audit trail. Every decision is recorded so claims support can show later what was decided and why. Records hold no personal data.

## Rules the decision must follow

- Waiting periods from the wording apply: the initial waiting period, specified-disease waiting periods and pre-existing-disease waiting periods. Accidents are not subject to the initial waiting period.
- Exclusions apply, except where the wording lists an exception.
- Endorsements override base clauses.
- Room rent and ICU are paid up to the wording's daily limits. If the room is above the eligible room rent, apply the room-rent ratio to the bill.
- Per-condition limits (for example cataract) and co-pay apply as the wording states.
- If the claim is missing a fact the decision needs, say so instead of guessing.

## Success measures

- An advisor gets a cited answer in under 5 seconds, against 10 to 20 minutes today.
- 100% of decisions cite a clause id and wording version for every reason.
- Zero decisions that a claims reviewer reverses because the tool used the wrong clause.

## Out of scope for this release

- Filing or settling claims with insurers.
- Premium quotes and underwriting.
- A customer-facing interface.

## Constraints

- Synthetic data only until the security review signs off.
- Every decision must be reproducible from the audit record.
- The service exposes a documented HTTP API; other teams will build on it.
