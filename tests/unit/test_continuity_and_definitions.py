"""Gaps in cover, grace-gap length, renewal labels and the associated-expenses definition.

Each test pins one rule the engine, the resolver or the domain models must keep; they run
without a database. The portability report's side of the gap rule is in
``tests/review/test_portability_credit.py``.
"""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import AssociatedExpensesParams, WordingVersion
from policy_advisor.domain.decision import Decision
from policy_advisor.domain.errors import NotInForce
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules import evaluate
from tests.factories import corpus_versions, line, make_claim, make_policy
from tests.properties.strategies import with_definition

ISSUE = date(2023, 6, 1)


def _versions(plan: str = "ALD-BAS") -> list[WordingVersion]:
    return list(corpus_versions(plan))


def _decide(policy: Policy, claim: Claim, versions: list[WordingVersion] | None = None) -> Decision:
    versions = versions or _versions(policy.plan_code)
    return evaluate(claim, policy, resolve_clauses(policy, versions, claim.admission_date))


def _ported(gap_days: int, *, years: int = 3) -> Policy:
    """Prior cover of ``years`` that ended ``gap_days`` days before the policy's issue date."""
    end = date.fromordinal(ISSUE.toordinal() - 1 - gap_days)
    start = end.replace(year=end.year - years)
    return make_policy("P-9201", issue=ISSUE, prior=[("portability", start, end, 500_000)])


# Associated-expenses definition (AC-EVA-08) -----------------------------------------------


@pytest.mark.spec("AC-EVA-08")
@pytest.mark.parametrize(
    "exempt", ["pharmacy_consumables", "implants_devices", "diagnostics", "icu"]
)
def test_a_definition_that_lists_an_exempt_kind_is_rejected(exempt: str) -> None:
    with pytest.raises(ValidationError, match="exempt line kinds"):
        AssociatedExpensesParams.model_validate({"kinds": ["associated_medical_expense", exempt]})
    assert AssociatedExpensesParams.model_validate(
        {"kinds": ["room", "associated_medical_expense"]}
    ).kinds == ("room", "associated_medical_expense")


@pytest.mark.spec("AC-EVA-08")
def test_the_engine_never_deducts_an_exempt_line_even_if_the_definition_lists_it() -> None:
    policy = make_policy("P-9202", issue=ISSUE)
    claim = make_claim(
        policy_id="P-9202",
        admission=date(2023, 9, 1),
        category="accident_fracture",
        accident=True,
        room_tariff_per_day=10_000,
        lines=[
            line("room", 30_000),
            line("associated_medical_expense", 20_000),
            line("pharmacy_consumables", 6_000),
            line("implants_devices", 50_000),
            line("diagnostics", 4_000),
        ],
    )
    wrong = with_definition(
        _versions(),
        ("associated_medical_expense", "pharmacy_consumables", "implants_devices", "diagnostics"),
    )
    assert (
        _decide(policy, claim, wrong).pre_copay_payable == _decide(policy, claim).pre_copay_payable
    )


# Gaps in prior cover (AC-CRD-05) ----------------------------------------------------------


@pytest.mark.spec("AC-CRD-05")
@pytest.mark.parametrize(("gap", "covered"), [(0, True), (10, True), (30, True), (31, False)])
def test_prior_cover_counts_only_without_a_gap_longer_than_the_grace_period(
    gap: int, covered: bool
) -> None:
    """Hernia has a 24-month waiting period on Alder Basic; three years of ported cover serve
    it, unless the prior cover ended more than the 30-day grace period before the issue date."""
    policy = _ported(gap)
    claim = make_claim(policy_id="P-9201", admission=date(2023, 9, 1), category="hernia")
    decision = _decide(policy, claim)
    if covered:
        assert decision.outcome != "not_covered"
    else:
        assert decision.outcome == "not_covered"
        assert "waiting_period" in {r.code for r in decision.reasons}


# Grace-gap length and renewal labels (AC-RES-06, AC-RES-07) ------------------------------


@pytest.mark.spec("AC-RES-07")
def test_a_grace_renewal_later_than_the_grace_period_is_not_in_force() -> None:
    """Term 2 starts 45 days after term 1 ended; the wording's grace period is 30 days."""
    policy = make_policy("P-9204", issue=ISSUE, renewals=[("grace", 45, None)])
    with pytest.raises(NotInForce, match="30-day grace period"):
        resolve_clauses(policy, _versions(), date(2024, 6, 10))
    within = make_policy("P-9204", issue=ISSUE, renewals=[("grace", 30, None)])
    assert resolve_clauses(within, _versions(), date(2024, 6, 10)).in_grace_gap is True


@pytest.mark.spec("AC-CRD-02")
def test_a_grace_renewal_later_than_the_grace_period_breaks_continuity() -> None:
    """Term 1 from 1 June 2022; term 2 begins 45 days after it ended. On 1 July 2024 the
    policy is 25 months old, but continuous cover only began with term 2."""
    policy = make_policy("P-9205", issue=date(2022, 6, 1), renewals=[("grace", 45, None)])
    claim = make_claim(policy_id="P-9205", admission=date(2024, 7, 1), category="hernia")
    decision = _decide(policy, claim)
    assert decision.term_no == 2
    assert decision.outcome == "not_covered"
    assert "waiting_period" in {r.code for r in decision.reasons}


@pytest.mark.spec("AC-RES-06")
@pytest.mark.parametrize(("renewal", "gap"), [("on_time", 5), ("grace", 0), ("late", 0)])
def test_a_renewal_label_must_match_the_gap_before_it(renewal: str, gap: int) -> None:
    with pytest.raises(ValidationError, match="renewal"):
        make_policy("P-9206", issue=ISSUE, renewals=[(renewal, gap, None)])


# Grace gap without a grace-period clause (AC-EVA-13) ------------------------------------


@pytest.mark.spec("AC-EVA-13")
def test_a_grace_gap_under_a_wording_without_a_grace_clause_still_gives_a_reason() -> None:
    versions = [
        v.model_copy(
            update={"clauses": tuple(c for c in v.clauses if c.params.rule != "grace_period")}
        )
        for v in _versions()
    ]
    policy = make_policy("P-9207", issue=ISSUE, renewals=[("grace", 10, None)])
    claim = make_claim(policy_id="P-9207", admission=date(2024, 6, 5))
    decision = _decide(policy, claim, versions)
    assert decision.outcome == "not_covered"
    assert [r.code for r in decision.reasons] == ["grace_period"]
    cited = decision.reasons[0].citation
    benefits = [c for c in versions[0].clauses if c.kind == "benefit"]
    assert cited.clause_id in {c.clause_id for c in benefits}
