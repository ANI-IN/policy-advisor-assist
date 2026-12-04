"""Portability credit invariants, written the Section 1 way (Hypothesis over any policy history).

The strategy is the one INV-1 and INV-2 use: one to four terms, any renewal pattern, any sum
insured per term, and optional prior cover by portability or migration, with or without
gaps before the cover that follows it.
"""

from __future__ import annotations

from datetime import timedelta
from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policy_advisor.domain.decision import Resolution
from policy_advisor.domain.policy import Policy
from policy_advisor.portability.credit import portability_credit
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules.credits import (
    continuous_chain,
    credited_sum_insured,
    gap_days,
    grace_days,
)
from tests.factories import corpus_versions
from tests.properties.strategies import policies


@st.composite
def policy_on_a_day(draw: st.DrawFn) -> tuple[Policy, Resolution]:
    """A policy and the resolution for a day inside one of its terms."""
    policy = draw(policies())
    term = draw(st.sampled_from(policy.terms))
    as_of = term.start + timedelta(days=draw(st.integers(0, (term.end - term.start).days)))
    return policy, resolve_clauses(policy, corpus_versions(policy.plan_code), as_of)


@pytest.mark.spec("AC-PRT-07")
@given(case=policy_on_a_day())
def test_the_report_credits_what_the_engine_credits(case: tuple[Policy, Resolution]) -> None:
    policy, resolution = case
    report = portability_credit(policy, resolution)
    chain = continuous_chain(policy, resolution.term, grace=grace_days(resolution))
    periods = [*report.waiting_periods, *([report.moratorium] if report.moratorium else [])]
    assert len(periods) == len(resolution.with_rule("waiting_period")) + len(
        resolution.with_rule("moratorium")
    )
    for credit in periods:
        number, _, unit = credit.period.partition(" ")
        expected = credited_sum_insured(chain, resolution.as_of, **{unit: int(number)})
        assert credit.credited_sum_insured == expected, credit.code
        bounds = [(s.sum_insured_from, s.sum_insured_to) for s in credit.slices]
        assert bounds[0][0] == 0
        assert bounds[-1][1] == report.sum_insured
        assert all(a[1] == b[0] for a, b in pairwise(bounds))
        assert all(low < high for low, high in bounds)


@pytest.mark.spec("AC-PRT-08")
@given(case=policy_on_a_day())
def test_ported_credit_never_exceeds_the_earlier_sum_insured(
    case: tuple[Policy, Resolution],
) -> None:
    policy, resolution = case
    report = portability_credit(policy, resolution)
    assert 0 <= report.ported_sum_insured <= report.sum_insured
    assert report.ported_sum_insured + report.fresh_sum_insured == report.sum_insured
    if report.prior_cover_counted:
        latest = max(policy.prior_cover, key=lambda p: p.end)
        assert report.ported_sum_insured <= latest.sum_insured
        held = [t.sum_insured for t in policy.terms if t.start <= resolution.term.start]
        assert report.ported_sum_insured <= min(held)
    else:
        assert report.ported_sum_insured == 0
        assert report.ported_months == 0


@pytest.mark.spec("AC-CRD-05")
@given(case=policy_on_a_day())
def test_counted_prior_cover_has_no_gap_longer_than_the_grace_period(
    case: tuple[Policy, Resolution],
) -> None:
    """Prior cover is credited only as an unbroken run up to the first term: every counted
    segment ends no more than the grace period before the next one starts."""
    policy, resolution = case
    report = portability_credit(policy, resolution)
    grace = grace_days(resolution) or 0
    counted = sorted(report.prior_cover, key=lambda p: p.start)
    assert bool(counted) is report.prior_cover_counted
    if not counted:
        return
    starts = [p.start for p in counted[1:]] + [policy.terms[0].start]
    for prior, next_start in zip(counted, starts, strict=True):
        assert gap_days(prior.end, next_start) <= grace, prior.policy_ref
    assert report.ported_months <= (policy.terms[0].start - counted[0].start).days // 28
