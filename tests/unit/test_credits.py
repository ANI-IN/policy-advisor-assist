"""Continuity chains and sum-insured slices (rules/credits.py)."""

from __future__ import annotations

from datetime import date

import pytest

from policy_advisor.rules.credits import (
    CoverSegment,
    add_months,
    continuous_chain,
    credited_sum_insured,
    slice_starts,
)
from tests.factories import make_policy


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2024, 1, 31), 1, date(2024, 2, 29)),
        (date(2023, 1, 31), 1, date(2023, 2, 28)),
        (date(2022, 6, 1), 24, date(2024, 6, 1)),
        (date(2022, 11, 15), 3, date(2023, 2, 15)),
    ],
)
def test_add_months_clamps_to_the_end_of_a_short_month(
    day: date, months: int, expected: date
) -> None:
    assert add_months(day, months) == expected


def test_a_late_renewal_ends_the_chain_and_drops_prior_cover() -> None:
    policy = make_policy(
        issue=date(2021, 1, 1),
        renewals=[("on_time", 0, None), ("late", 40, None), ("on_time", 0, None)],
        prior=[("portability", date(2019, 1, 1), date(2020, 12, 31), 500_000)],
    )
    chain = continuous_chain(policy, policy.terms[3])
    assert [s.start for s in chain] == [policy.terms[3].start, policy.terms[2].start]


def test_prior_cover_extends_an_unbroken_chain() -> None:
    policy = make_policy(
        issue=date(2021, 1, 1),
        renewals=[("grace", 10, None)],
        prior=[("migration", date(2019, 1, 1), date(2020, 12, 31), 300_000)],
    )
    chain = continuous_chain(policy, policy.terms[1])
    assert chain[-1] == CoverSegment(date(2019, 1, 1), date(2020, 12, 31), 300_000)
    assert len(chain) == 3


def test_each_sum_insured_level_has_its_own_start() -> None:
    chain = [
        CoverSegment(date(2024, 1, 1), date(2024, 12, 31), 700_000),
        CoverSegment(date(2023, 1, 1), date(2023, 12, 31), 500_000),
        CoverSegment(date(2021, 1, 1), date(2022, 12, 31), 300_000),
    ]
    assert slice_starts(chain) == [
        (300_000, date(2021, 1, 1)),
        (500_000, date(2023, 1, 1)),
        (700_000, date(2024, 1, 1)),
    ]
    assert credited_sum_insured(chain, date(2024, 6, 1), months=24) == 300_000
    assert credited_sum_insured(chain, date(2025, 1, 1), months=24) == 500_000
    assert credited_sum_insured(chain, date(2022, 12, 31), months=24) == 0
    assert credited_sum_insured(chain, date(2024, 1, 31), days=30) == 700_000


def test_credit_needs_a_period() -> None:
    chain = [CoverSegment(date(2024, 1, 1), date(2024, 12, 31), 500_000)]
    with pytest.raises(ValueError, match="months or days"):
        credited_sum_insured(chain, date(2024, 6, 1))
