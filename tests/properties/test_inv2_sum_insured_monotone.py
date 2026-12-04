"""INV-2: payable never rises when the sum insured falls."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import WordingVersion
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules import evaluate
from tests.properties.strategies import policy_and_claim


def _payable(policy: Policy, claim: Claim, versions: list[WordingVersion]) -> int:
    resolution = resolve_clauses(policy, versions, claim.admission_date)
    return evaluate(claim, policy, resolution).payable


@pytest.mark.spec("INV-2")
@given(case=policy_and_claim(), cut=st.integers(1, 99))
def test_lower_sum_insured_never_pays_more(
    case: tuple[Policy, Claim, list[WordingVersion]], cut: int
) -> None:
    """Lower the sum insured of the term that covers the admission by ``cut`` percent."""
    policy, claim, versions = case
    term = resolve_clauses(policy, versions, claim.admission_date).term
    lowered = max(1, term.sum_insured * (100 - cut) // 100)
    terms = tuple(
        t.model_copy(update={"sum_insured": lowered}) if t.term_no == term.term_no else t
        for t in policy.terms
    )
    smaller = policy.model_copy(update={"terms": terms})
    assert _payable(smaller, claim, versions) <= _payable(policy, claim, versions)
