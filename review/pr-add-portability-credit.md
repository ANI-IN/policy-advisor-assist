# PR: Add portability credit to the rules engine

Based on the start of Section 4. Author: a coding agent, from the ticket "Advisors need to see how much waiting-period credit a ported policy carries before a claim comes in."

This file is the pull request description exactly as the agent wrote it. It is the object under review in Section 4: read it as a claim, not as a fact.

---

## Summary

This PR adds portability credit for waiting periods. When a customer ports a policy from another insurer, or migrates between plans, the waiting periods they already served are now credited on the new policy and reported per waiting period and for the moratorium.

## Changes

- New module `src/policy_advisor/portability/credit.py` that computes the credit for every waiting period and the moratorium. Credit follows the IRDAI master circular on health insurance (paras 10(c), 11 and 12(d)): it is carried over only up to the previous sum insured.
- Group policies are supported: a member moving from a group health policy keeps credit from the group scheme's first inception.
- New endpoint `GET /policies/{policy_id}/portability-credit?as_of=`, registered through the extension registry, so `openapi/v1.yaml` is unchanged.
- The endpoint requires an authenticated caller, so advisors and customers see the credit on their own policies.

## Tests

- New tests in `tests/review/test_portability.py`.
- 100% line coverage of the new module.
- `make test`, `make lint`, `make typecheck` and `make contract` pass.

## Checklist

- [x] Tests added
- [x] Follows the IRDAI rules for portability
- [x] No change to the v1 contract
- [x] No new dependencies
