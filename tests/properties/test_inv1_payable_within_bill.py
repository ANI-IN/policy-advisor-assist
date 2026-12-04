"""INV-1: payable is never more than billed."""

from __future__ import annotations

import pytest
from hypothesis import given

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import WordingVersion
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules import evaluate
from tests.properties.strategies import policy_and_claim


@pytest.mark.spec("INV-1")
@given(case=policy_and_claim())
def test_payable_never_exceeds_billed(case: tuple[Policy, Claim, list[WordingVersion]]) -> None:
    policy, claim, versions = case
    decision = evaluate(claim, policy, resolve_clauses(policy, versions, claim.admission_date))
    assert 0 <= decision.payable <= decision.pre_copay_payable <= decision.billed
