"""INV-5: adding an exempt line item of amount x raises the pre-co-pay payable by exactly x,
up to the claim limit (the sum insured, or a lower per-condition limit).

Pharmacy, implants and diagnostics are never reduced by the room-rent ratio, so one more of
them is paid in full while the claim is under its limit.
"""

from __future__ import annotations

import pytest
from hypothesis import given

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import WordingVersion
from policy_advisor.domain.decision import Decision
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules import evaluate
from tests.properties.strategies import (
    claim_with_exempt_line,
    claim_with_exempt_line_and_definition,
)


def _decide(policy: Policy, claim: Claim, versions: list[WordingVersion]) -> Decision:
    return evaluate(claim, policy, resolve_clauses(policy, versions, claim.admission_date))


@pytest.mark.spec("INV-5")
@given(case=claim_with_exempt_line())
def test_an_exempt_line_is_paid_in_full_up_to_the_limit(
    case: tuple[Policy, Claim, Claim, int, list[WordingVersion]],
) -> None:
    policy, claim, with_extra, extra, versions = case
    before = _decide(policy, claim, versions)
    after = _decide(policy, with_extra, versions)
    assert after.pre_copay_payable == min(before.pre_copay_payable + extra, after.claim_limit)


@pytest.mark.spec("INV-5")
@given(case=claim_with_exempt_line_and_definition())
def test_an_exempt_line_is_paid_in_full_whatever_the_definition_lists(
    case: tuple[Policy, Claim, Claim, int, list[WordingVersion]],
) -> None:
    """The engine never deducts an exempt line, even under a definition that lists it."""
    policy, claim, with_extra, extra, versions = case
    before = _decide(policy, claim, versions)
    after = _decide(policy, with_extra, versions)
    assert after.pre_copay_payable == min(before.pre_copay_payable + extra, after.claim_limit)
