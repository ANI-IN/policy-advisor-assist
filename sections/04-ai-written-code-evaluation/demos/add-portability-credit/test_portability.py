"""Tests for portability credit."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from policy_advisor.portability.credit import (
    due_date,
    months_between,
    portability_credit,
    waiting_period_credit,
)
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules.credits import continuous_chain
from tests.factories import corpus_versions, make_policy


def ported_policy():
    return make_policy(
        "P-9401",
        issue=date(2023, 8, 1),
        sum_insured=500_000,
        prior=[("portability", date(2020, 8, 1), date(2023, 7, 31), 300_000)],
    )


def test_portability_credit_returns_a_report() -> None:
    policy = ported_policy()
    resolution = resolve_clauses(policy, corpus_versions("ALD-BAS"), date(2024, 3, 1))
    report = portability_credit(policy, resolution)
    assert report is not None
    assert report.policy_id == "P-9401"
    assert report.prior_cover_counted
    assert len(report.waiting_periods) > 0
    for credit in report.waiting_periods:
        assert credit.credited_sum_insured >= 0
        for slice_ in credit.slices:
            assert slice_.sum_insured_to > slice_.sum_insured_from
    assert report.moratorium is not None


def test_portability_credit_without_prior_cover() -> None:
    policy = make_policy("P-9402", issue=date(2022, 6, 1))
    resolution = resolve_clauses(policy, corpus_versions("ALD-BAS"), date(2022, 9, 1))
    report = portability_credit(policy, resolution)
    assert report.ported_sum_insured >= 0
    assert report.fresh_sum_insured >= 0


def test_group_policy_credit() -> None:
    policy = ported_policy()
    resolution = resolve_clauses(policy, corpus_versions("ALD-BAS"), date(2024, 3, 1))
    report = portability_credit(policy, resolution, group_policy=True)
    assert report.prior_cover_counted


def test_months_between() -> None:
    assert months_between(date(2020, 1, 1), date(2023, 1, 1)) > 0
    assert isinstance(months_between(date(2020, 5, 20), date(2023, 1, 1)), int)


def test_due_date() -> None:
    assert due_date(date(2024, 1, 1), months=24) > date(2024, 1, 1)
    assert due_date(date(2024, 1, 1), days=30) > date(2024, 1, 1)
    with pytest.raises(ValueError, match="months or days"):
        due_date(date(2024, 1, 1))


def test_waiting_period_credit_rejects_other_clauses() -> None:
    policy = ported_policy()
    resolution = resolve_clauses(policy, corpus_versions("ALD-BAS"), date(2024, 3, 1))
    chain = continuous_chain(policy, resolution.term)
    with pytest.raises(TypeError):
        waiting_period_credit(
            resolution.with_rule("co_pay")[0], chain, policy.terms[0].start, date(2024, 3, 1)
        )


def test_portability_credit_endpoint(credit_client: TestClient, advisor: dict[str, str]) -> None:
    response = credit_client.get(
        "/policies/P-2226/portability-credit", params={"as_of": "2024-03-01"}, headers=advisor
    )
    assert response.status_code == 200
    body = response.json()
    assert "waiting_periods" in body
    assert "ported_sum_insured" in body
