"""Acceptance tests for continuity credit and the moratorium (spec section 4, AC-CRD)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from policy_advisor.domain.policy import PriorCover
from policy_advisor.store.db import Database
from tests.factories import add_policy, claim_body, codes, evaluate, line, make_policy


@pytest.mark.spec("AC-CRD-01")
def test_renewal_within_grace_keeps_waiting_period_credit(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    add_policy(
        database,
        make_policy(
            "P-9101", issue=date(2022, 1, 10), renewals=[("grace", 20, None), ("on_time", 0, None)]
        ),
    )
    decision = evaluate(seeded, advisor, claim_body("P-9101", date(2024, 3, 1), category="hernia"))
    assert decision["term_no"] == 3
    assert decision["outcome"] == "covered_with_limits"
    assert "waiting_period" not in codes(decision)


@pytest.mark.spec("AC-CRD-02")
def test_a_late_renewal_restarts_waiting_periods(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    add_policy(
        database,
        make_policy(
            "P-9102", issue=date(2022, 1, 10), renewals=[("late", 45, None), ("on_time", 0, None)]
        ),
    )
    decision = evaluate(seeded, advisor, claim_body("P-9102", date(2024, 3, 15), category="hernia"))
    assert decision["term_no"] == 3
    assert decision["outcome"] == "not_covered"
    assert codes(decision)["waiting_period"]["citation"]["clause_id"] == "ALD-BAS-3.2"


@pytest.mark.spec("AC-CRD-03")
@pytest.mark.parametrize("source", ["portability", "migration"])
def test_prior_cover_counts_only_up_to_the_previous_sum_insured(
    seeded: TestClient, advisor: dict[str, str], database: Database, source: str
) -> None:
    policy = make_policy("P-9103", issue=date(2023, 6, 1), sum_insured=500_000)
    prior = PriorCover(
        source=source,  # type: ignore[arg-type]
        insurer_code="TEK" if source == "portability" else "ALD",
        plan_code="TEK-FAM" if source == "portability" else "ALD-PLS",
        policy_ref="PRIOR-1",
        start=date(2020, 6, 1),
        end=date(2023, 5, 31),
        sum_insured=300_000,
    )
    add_policy(
        database,
        policy.model_copy(update={"prior_cover": (prior,), "first_inception": prior.start}),
    )
    decision = evaluate(
        seeded,
        advisor,
        claim_body(
            "P-9103",
            date(2023, 9, 1),
            category="hernia",
            lines=[
                line("room", 9000),
                line("associated_medical_expense", 350000),
                line("pharmacy_consumables", 41000),
            ],
        ),
    )
    assert decision["outcome"] == "covered_with_limits"
    assert decision["claim_limit"] == 300_000
    assert decision["pre_copay_payable"] == 300_000
    assert decision["payable"] == 285_000
    reasons = codes(decision)
    assert reasons["waiting_period_partial"]["citation"]["clause_id"] == "ALD-BAS-6.4"
    assert reasons["claim_limit"]["amount"] == -100_000

    fresh = make_policy("P-9104", issue=date(2023, 6, 1), sum_insured=500_000)
    add_policy(database, fresh)
    without_prior = evaluate(
        seeded, advisor, claim_body("P-9104", date(2023, 9, 1), category="hernia")
    )
    assert without_prior["outcome"] == "not_covered"


@pytest.mark.spec("AC-CRD-04")
def test_the_moratorium_stops_non_disclosure_after_60_months(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    policy = make_policy(
        "P-9105",
        issue=date(2021, 6, 1),
        renewals=[("on_time", 0, None)],
        prior=[("portability", date(2017, 6, 1), date(2021, 5, 31), 500_000)],
    )
    add_policy(database, policy)
    protected = evaluate(
        seeded, advisor, claim_body("P-9105", date(2022, 8, 1), non_disclosure_alleged=True)
    )
    assert protected["outcome"] == "covered_with_limits"
    assert codes(protected)["moratorium"]["citation"]["clause_id"] == "ALD-BAS-6.5"

    add_policy(
        database, make_policy("P-9106", issue=date(2021, 6, 1), renewals=[("on_time", 0, None)])
    )
    exposed = evaluate(
        seeded, advisor, claim_body("P-9106", date(2022, 8, 1), non_disclosure_alleged=True)
    )
    assert exposed["outcome"] == "not_covered"
    assert codes(exposed)["non_disclosure"]["citation"]["clause_id"] == "ALD-BAS-6.5"
