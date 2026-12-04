"""Portability credit: targeted tests (specs/portability.spec.md, AC-PRT).

The first two are the targeted tests from the Section 4 hardening step: the sum-insured limit
on credit (AC-PRT-01) and the waiting-period boundary (AC-PRT-02). Each expected value is
worked out by hand from the synthetic Alder Basic wording, not read back from the code.
"""

from __future__ import annotations

from datetime import date

import pytest

from policy_advisor.domain.policy import Policy
from policy_advisor.portability.credit import (
    PortabilityCredit,
    SliceCredit,
    WaitingPeriodCredit,
    due_date,
    months_between,
    portability_credit,
    waiting_period_credit,
)
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules.credits import continuous_chain
from tests.factories import corpus_versions, make_policy


def credit_on(policy: Policy, as_of: date) -> PortabilityCredit:
    return portability_credit(policy, resolve_clauses(policy, corpus_versions("ALD-BAS"), as_of))


def period(report: PortabilityCredit, code: str) -> WaitingPeriodCredit:
    return next(w for w in report.waiting_periods if w.code == code)


def ported_policy() -> Policy:
    """Ported from 300,000 to 500,000 on 1 August 2023 (the shape of corpus policy P-2226)."""
    return make_policy(
        "P-9301",
        issue=date(2023, 8, 1),
        sum_insured=500_000,
        renewals=[("on_time", 0, None), ("on_time", 0, None)],
        prior=[("portability", date(2020, 8, 1), date(2023, 7, 31), 300_000)],
    )


@pytest.mark.spec("AC-PRT-01")
def test_credit_stops_at_the_previous_sum_insured() -> None:
    report = credit_on(ported_policy(), date(2024, 3, 1))
    assert report.prior_cover_counted
    assert report.ported_sum_insured == 300_000
    assert report.fresh_sum_insured == 200_000
    # Specified diseases, 24 months: served on the ported 300,000 since 1 August 2022; the
    # 200,000 increase started on 1 August 2023 and is served on 1 August 2025.
    assert period(report, "Excl02").slices == (
        SliceCredit(
            sum_insured_from=0,
            sum_insured_to=300_000,
            cover_from=date(2020, 8, 1),
            served_on=date(2022, 8, 1),
            served=True,
            from_prior_cover=True,
        ),
        SliceCredit(
            sum_insured_from=300_000,
            sum_insured_to=500_000,
            cover_from=date(2023, 8, 1),
            served_on=date(2025, 8, 1),
            served=False,
            from_prior_cover=False,
        ),
    )
    assert period(report, "Excl02").credited_sum_insured == 300_000
    assert period(report, "Excl01").credited_sum_insured == 300_000
    # The 30-day initial period was served on the increase too, on 31 August 2023.
    assert period(report, "Excl03").credited_sum_insured == 500_000


@pytest.mark.spec("AC-PRT-01")
def test_the_increase_is_credited_once_its_own_period_is_served() -> None:
    report = credit_on(ported_policy(), date(2025, 8, 1))
    assert period(report, "Excl02").credited_sum_insured == 500_000
    assert period(report, "Excl01").credited_sum_insured == 300_000


@pytest.mark.spec("AC-PRT-02")
@pytest.mark.parametrize(
    ("as_of", "credited"),
    [(date(2024, 1, 30), 0), (date(2024, 1, 31), 500_000)],
)
def test_a_waiting_period_is_served_on_its_due_date_and_not_before(
    as_of: date, credited: int
) -> None:
    policy = make_policy(
        "P-9302",
        issue=date(2022, 1, 31),
        renewals=[("on_time", 0, None), ("on_time", 0, None)],
    )
    assert period(credit_on(policy, as_of), "Excl02").credited_sum_insured == credited


@pytest.mark.spec("AC-PRT-02")
def test_a_waiting_period_in_days_is_served_that_many_days_later() -> None:
    policy = make_policy("P-9303", issue=date(2022, 1, 31))
    assert period(credit_on(policy, date(2022, 3, 1)), "Excl03").credited_sum_insured == 0
    assert period(credit_on(policy, date(2022, 3, 2)), "Excl03").credited_sum_insured == 500_000


@pytest.mark.spec("AC-PRT-02")
def test_due_dates_clamp_to_the_end_of_a_short_month() -> None:
    assert due_date(date(2024, 1, 31), months=1) == date(2024, 2, 29)
    assert due_date(date(2023, 1, 31), months=1) == date(2023, 2, 28)
    assert due_date(date(2024, 1, 31), days=30) == date(2024, 3, 1)
    with pytest.raises(ValueError, match=r"^a waiting period has months or days$"):
        due_date(date(2024, 1, 31))


@pytest.mark.spec("AC-PRT-03")
def test_a_late_renewal_drops_the_earlier_cover() -> None:
    policy = make_policy(
        "P-9304",
        issue=date(2021, 6, 1),
        renewals=[("late", 40, None)],
        prior=[("portability", date(2019, 6, 1), date(2021, 5, 31), 500_000)],
    )
    before = credit_on(policy, date(2021, 9, 1))
    assert before.prior_cover_counted
    assert before.prior_cover == policy.prior_cover
    assert before.ported_months == 24
    assert before.ported_sum_insured == 500_000

    after = credit_on(policy, date(2022, 9, 1))
    assert after.term_no == 2
    assert not after.prior_cover_counted
    assert after.prior_cover == ()
    assert after.ported_months == 0
    assert after.ported_sum_insured == 0
    assert after.fresh_sum_insured == 500_000
    assert all(not s.from_prior_cover for w in after.waiting_periods for s in w.slices)


@pytest.mark.spec("AC-PRT-04")
def test_a_lower_sum_insured_after_porting_limits_the_credit() -> None:
    policy = make_policy(
        "P-9305",
        issue=date(2022, 6, 1),
        sum_insured=300_000,
        renewals=[("on_time", 0, 700_000)],
        prior=[("migration", date(2019, 6, 1), date(2022, 5, 31), 1_000_000)],
    )
    report = credit_on(policy, date(2024, 1, 15))
    assert report.sum_insured == 700_000
    assert report.ported_sum_insured == 300_000
    assert report.fresh_sum_insured == 400_000
    assert [
        (s.sum_insured_from, s.sum_insured_to, s.cover_from)
        for s in period(report, "Excl02").slices
    ] == [
        (0, 300_000, date(2019, 6, 1)),
        (300_000, 700_000, date(2023, 6, 1)),
    ]
    assert period(report, "Excl02").credited_sum_insured == 300_000


@pytest.mark.spec("AC-PRT-05")
def test_ported_months_are_whole_calendar_months() -> None:
    policy = make_policy(
        "P-9306",
        issue=date(2023, 6, 1),
        prior=[("portability", date(2020, 2, 15), date(2023, 5, 31), 500_000)],
    )
    assert credit_on(policy, date(2023, 7, 1)).ported_months == 39
    assert credit_on(make_policy("P-9307"), date(2022, 7, 1)).ported_months == 0


@pytest.mark.spec("AC-PRT-05")
@pytest.mark.parametrize(
    ("start", "end", "months"),
    [
        (date(2020, 6, 1), date(2023, 6, 1), 36),
        (date(2020, 6, 2), date(2023, 6, 1), 35),
        (date(2020, 1, 31), date(2020, 2, 29), 1),
        (date(2020, 1, 31), date(2020, 2, 28), 0),
        (date(2024, 5, 10), date(2024, 3, 1), 0),
    ],
)
def test_months_between(start: date, end: date, months: int) -> None:
    assert months_between(start, end) == months


@pytest.mark.spec("AC-PRT-06")
def test_every_period_cites_its_clause_at_the_version_in_force() -> None:
    policy = ported_policy()
    resolution = resolve_clauses(policy, corpus_versions("ALD-BAS"), date(2024, 3, 1))
    report = portability_credit(policy, resolution)
    assert report.policy_id == "P-9301"
    assert report.as_of == date(2024, 3, 1)
    assert report.term_no == 1
    assert [(w.code, w.scope, w.period, w.citation.clause_id) for w in report.waiting_periods] == [
        ("Excl03", "initial", "30 days", "ALD-BAS-3.1"),
        ("Excl02", "specific_disease", "24 months", "ALD-BAS-3.2"),
        ("Excl01", "pre_existing", "36 months", "ALD-BAS-3.3"),
    ]
    assert report.moratorium is not None
    moratorium = report.moratorium
    assert (moratorium.code, moratorium.scope, moratorium.period) == (
        "moratorium",
        "moratorium",
        "60 months",
    )
    assert report.moratorium.citation.clause_id == "ALD-BAS-6.5"
    # 60 months from 1 August 2020 is 1 August 2025: not yet served on 1 March 2024.
    assert report.moratorium.credited_sum_insured == 0
    assert report.continuity_clause is not None
    assert report.continuity_clause.clause_id == "ALD-BAS-6.4"
    cited = [w.citation for w in report.waiting_periods] + [report.moratorium.citation]
    assert {c.version for c in cited} | {report.continuity_clause.version} == {resolution.version}


@pytest.mark.spec("AC-PRT-06")
def test_only_waiting_periods_and_the_moratorium_have_a_credit() -> None:
    policy = ported_policy()
    resolution = resolve_clauses(policy, corpus_versions("ALD-BAS"), date(2024, 3, 1))
    co_pay = resolution.with_rule("co_pay")[0]
    chain = continuous_chain(policy, resolution.term)
    with pytest.raises(TypeError, match="not a waiting period"):
        waiting_period_credit(co_pay, chain, policy.terms[0].start, date(2024, 3, 1))


@pytest.mark.spec("AC-PRT-06")
def test_a_wording_without_continuity_or_moratorium_clauses_reports_none() -> None:
    policy = ported_policy()
    resolution = resolve_clauses(policy, corpus_versions("ALD-BAS"), date(2024, 3, 1))
    kept = tuple(
        c for c in resolution.clauses if c.params.rule not in ("continuity_credit", "moratorium")
    )
    report = portability_credit(policy, resolution.model_copy(update={"clauses": kept}))
    assert report.continuity_clause is None
    assert report.moratorium is None
    assert len(report.waiting_periods) == 3


def _ported(gap_days: int, *, years: int = 3) -> Policy:
    """Prior cover of ``years`` that ended ``gap_days`` days before 1 June 2023 (the issue)."""
    issue = date(2023, 6, 1)
    end = date.fromordinal(issue.toordinal() - 1 - gap_days)
    start = end.replace(year=end.year - years)
    return make_policy("P-9201", issue=issue, prior=[("portability", start, end, 500_000)])


@pytest.mark.spec("AC-CRD-05")
@pytest.mark.parametrize(("gap", "counted"), [(10, True), (31, False)])
def test_the_portability_report_agrees_about_gaps(gap: int, counted: bool) -> None:
    policy = _ported(gap)
    resolution = resolve_clauses(policy, list(corpus_versions("ALD-BAS")), date(2023, 9, 1))
    report = portability_credit(policy, resolution)
    assert report.prior_cover_counted is counted
    assert report.prior_cover == (policy.prior_cover if counted else ())
    assert (report.ported_months > 0) is counted
    assert (report.ported_sum_insured > 0) is counted


@pytest.mark.spec("AC-CRD-05")
def test_a_gap_between_two_prior_covers_drops_the_earlier_one() -> None:
    policy = make_policy(
        "P-9203",
        issue=date(2023, 6, 1),
        prior=[
            ("migration", date(2016, 6, 1), date(2019, 5, 31), 500_000),
            ("portability", date(2020, 6, 1), date(2023, 5, 31), 500_000),
        ],
    )
    report = portability_credit(
        policy, resolve_clauses(policy, list(corpus_versions("ALD-BAS")), date(2023, 9, 1))
    )
    assert [p.policy_ref for p in report.prior_cover] == ["PRIOR-1"]
    assert report.ported_months == 36
