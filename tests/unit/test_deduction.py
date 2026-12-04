"""Room, ICU and proportionate deduction per line (rules/deduction.py)."""

from __future__ import annotations

from policy_advisor.domain.clauses import DailyLimitParams
from policy_advisor.rules.deduction import assess_lines, daily_limit
from tests.factories import line, make_claim

ASSOCIATED = frozenset({"associated_medical_expense"})


def test_daily_limit_is_a_percentage_capped_where_the_wording_caps_it() -> None:
    assert (
        daily_limit(
            DailyLimitParams(applies_to="room", percent_of_sum_insured=1, daily_cap=None), 300_000
        )
        == 3000
    )
    assert (
        daily_limit(
            DailyLimitParams(applies_to="room", percent_of_sum_insured=2, daily_cap=5000), 500_000
        )
        == 5000
    )


def test_only_associated_expenses_are_reduced_in_proportion() -> None:
    claim = make_claim(
        room_tariff_per_day=4000,
        lines=[
            line("room", 12000),
            line("associated_medical_expense", 10000),
            line("pharmacy_consumables", 7000),
            line("diagnostics", 3000),
            line("implants_devices", 50000),
        ],
    )
    assessed = assess_lines(claim, room_limit=2000, icu_limit=None, proportionate_kinds=ASSOCIATED)
    assert [a.allowed for a in assessed] == [6000, 5000, 7000, 3000, 50000]
    assert [a.rule for a in assessed] == [
        "room_rent_limit",
        "proportionate_deduction",
        None,
        None,
        None,
    ]


def test_icu_is_limited_per_icu_day_and_never_proportionate() -> None:
    claim = make_claim(
        icu_days=2, room_tariff_per_day=4000, lines=[line("room", 12000), line("icu", 30000)]
    )
    assessed = assess_lines(claim, room_limit=2000, icu_limit=10000, proportionate_kinds=ASSOCIATED)
    assert [(a.allowed, a.reduction) for a in assessed] == [(6000, 6000), (20000, 10000)]


def test_proportionate_amounts_round_down() -> None:
    claim = make_claim(room_tariff_per_day=3000, lines=[line("associated_medical_expense", 1000)])
    (only,) = assess_lines(claim, room_limit=2000, icu_limit=None, proportionate_kinds=ASSOCIATED)
    assert only.allowed == 666
