"""Acceptance tests for POST /coverage/evaluate (spec section 4, AC-EVA, ticket T3).

Alder Basic (current versions): room 2% of sum insured up to Rs 5,000 a day, ICU 5% up to
Rs 10,000 a day, 5% co-pay. With a sum insured of Rs 5,00,000 the limits are Rs 5,000 and
Rs 10,000 a day.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.store.db import Database
from tests.factories import add_policy, claim_body, codes, evaluate, line, make_policy

PROBLEM = "https://acceler.example/problems/"


@pytest.fixture
def basic(seeded: TestClient, database: Database) -> TestClient:
    """P-9001: Alder Basic, Rs 5,00,000, issued 1 June 2023, renewed on time three times."""
    add_policy(
        database, make_policy("P-9001", issue=date(2023, 6, 1), renewals=[("on_time", 0, None)] * 3)
    )
    return seeded


@pytest.mark.spec("AC-EVA-01")
def test_a_decision_has_an_outcome_amounts_and_cited_reasons(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10)))
    assert decision["outcome"] in {
        "covered",
        "covered_with_limits",
        "not_covered",
        "insufficient_information",
    }
    uuid.UUID(decision["decision_id"])
    assert decision["billed"] == 39000
    assert decision["payable"] == 39000 * 95 // 100
    assert decision["reasons"]
    for reason in decision["reasons"]:
        citation = reason["citation"]
        assert citation["clause_id"].startswith("ALD-BAS-")
        assert citation["version"] == "v2"
        assert citation["wording_id"] == "ALD-BAS@v2"


@pytest.mark.spec("AC-EVA-02")
def test_the_thirty_day_waiting_period_excludes_all_but_accidents(
    basic: TestClient, advisor: dict[str, str]
) -> None:
    illness = evaluate(basic, advisor, claim_body(admission=date(2023, 6, 20)))
    assert illness["outcome"] == "not_covered"
    assert codes(illness)["waiting_period"]["citation"]["clause_id"] == "ALD-BAS-3.1"
    accident = evaluate(
        basic,
        advisor,
        claim_body(admission=date(2023, 6, 20), category="accident_fracture", accident=True),
    )
    assert accident["outcome"] == "covered_with_limits"
    assert codes(accident)["waiting_period_exception"]["citation"]["clause_id"] == "ALD-BAS-3.1.1"


@pytest.mark.spec("AC-EVA-03")
def test_specified_disease_waiting_is_24_months_on_alder_and_36_on_teak(
    basic: TestClient, advisor: dict[str, str], database: Database
) -> None:
    early = evaluate(basic, advisor, claim_body(admission=date(2025, 5, 31), category="hernia"))
    assert early["outcome"] == "not_covered"
    assert codes(early)["waiting_period"]["citation"]["clause_id"] == "ALD-BAS-3.2"
    served = evaluate(basic, advisor, claim_body(admission=date(2025, 6, 1), category="hernia"))
    assert served["outcome"] == "covered_with_limits"

    add_policy(
        database,
        make_policy(
            "P-9002", plan="TEK-FAM", issue=date(2023, 6, 1), renewals=[("on_time", 0, None)] * 3
        ),
    )
    teak_early = evaluate(
        basic, advisor, claim_body("P-9002", date(2025, 6, 15), category="hernia")
    )
    assert teak_early["outcome"] == "not_covered"
    assert codes(teak_early)["waiting_period"]["citation"]["clause_id"] == "TEK-FAM-3.2"
    teak_served = evaluate(
        basic, advisor, claim_body("P-9002", date(2026, 6, 1), category="hernia")
    )
    assert teak_served["outcome"] != "not_covered"


@pytest.mark.spec("AC-EVA-04")
def test_declared_pre_existing_disease_waits_36_months(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    add_policy(
        database,
        make_policy(
            "P-9003",
            issue=date(2023, 6, 1),
            renewals=[("on_time", 0, None)] * 3,
            declared=("diabetes_complication",),
        ),
    )
    early = evaluate(
        seeded, advisor, claim_body("P-9003", date(2026, 5, 31), category="diabetes_complication")
    )
    assert early["outcome"] == "not_covered"
    assert codes(early)["waiting_period"]["citation"]["clause_id"] == "ALD-BAS-3.3"
    served = evaluate(
        seeded, advisor, claim_body("P-9003", date(2026, 6, 1), category="diabetes_complication")
    )
    assert served["outcome"] == "covered_with_limits"
    undeclared = evaluate(
        seeded, advisor, claim_body("P-9003", date(2024, 6, 1), category="asthma")
    )
    assert undeclared["outcome"] == "covered_with_limits"


@pytest.mark.spec("AC-EVA-05")
def test_an_exclusion_applies_unless_its_exception_covers_the_claim(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    cosmetic = evaluate(
        seeded, advisor, claim_body("P-2207", date(2025, 6, 10), category="cosmetic_surgery")
    )
    assert cosmetic["outcome"] == "not_covered"
    assert cosmetic["payable"] == 0
    reason = codes(cosmetic)["exclusion"]
    assert reason["citation"]["clause_id"] == "ALD-BAS-4.5"
    assert "Excl08" in reason["message"]

    burns = evaluate(
        seeded,
        advisor,
        claim_body("P-2207", date(2025, 6, 10), category="reconstruction_after_burns"),
    )
    assert burns["outcome"] == "covered_with_limits"
    citation = codes(burns)["exclusion_exception"]["citation"]
    assert citation["clause_id"] == "ALD-BAS-4.5.1"
    assert citation["endorsement_id"] == "END-ALD-BAS-2024-01"

    before_endorsement = evaluate(
        seeded,
        advisor,
        claim_body("P-2207", date(2024, 8, 1), category="reconstruction_after_burns"),
    )
    assert before_endorsement["outcome"] == "not_covered"


@pytest.mark.spec("AC-EVA-06")
def test_room_charges_are_paid_up_to_the_room_limit(
    basic: TestClient, advisor: dict[str, str]
) -> None:
    decision = evaluate(
        basic,
        advisor,
        claim_body(
            room_tariff_per_day=8000,
            billing_practice="uniform",
            lines=[
                line("room", 24000),
                line("associated_medical_expense", 20000),
                line("pharmacy_consumables", 6000),
            ],
        ),
    )
    room = codes(decision)["room_rent_limit"]
    assert room["amount"] == -9000
    assert room["citation"]["clause_id"] == "ALD-BAS-5.1"
    assert decision["pre_copay_payable"] == 41000
    assert decision["payable"] == 38950


@pytest.mark.spec("AC-EVA-07")
def test_icu_charges_are_paid_up_to_the_icu_limit(
    basic: TestClient, advisor: dict[str, str]
) -> None:
    decision = evaluate(
        basic,
        advisor,
        claim_body(
            days=4,
            icu_days=2,
            lines=[line("room", 12000), line("icu", 30000), line("pharmacy_consumables", 5000)],
        ),
    )
    icu = codes(decision)["icu_limit"]
    assert icu["amount"] == -10000
    assert icu["citation"]["clause_id"] == "ALD-BAS-5.2"
    assert decision["pre_copay_payable"] == 12000 + 20000 + 5000


PROPORTIONATE_LINES = [
    line("room", 30000),
    line("associated_medical_expense", 40000),
    line("pharmacy_consumables", 10000),
    line("implants_devices", 20000),
    line("diagnostics", 5000),
    line("icu", 8000),
]


@pytest.mark.spec("AC-EVA-08")
def test_proportionate_deduction_touches_only_associated_medical_expenses(
    basic: TestClient, advisor: dict[str, str]
) -> None:
    decision = evaluate(
        basic, advisor, claim_body(room_tariff_per_day=10000, icu_days=1, lines=PROPORTIONATE_LINES)
    )
    reasons = codes(decision)
    assert reasons["room_rent_limit"]["amount"] == -15000
    assert reasons["proportionate_deduction"]["amount"] == -20000
    assert reasons["proportionate_deduction"]["citation"]["clause_id"] == "ALD-BAS-5.3"
    # room 15,000 + associated 20,000 + pharmacy, implants, diagnostics and ICU in full
    assert decision["pre_copay_payable"] == 15000 + 20000 + 10000 + 20000 + 5000 + 8000


@pytest.mark.spec("AC-EVA-09")
def test_no_proportionate_deduction_without_room_category_billing(
    basic: TestClient, advisor: dict[str, str]
) -> None:
    decision = evaluate(
        basic,
        advisor,
        claim_body(
            room_tariff_per_day=10000,
            icu_days=1,
            billing_practice="uniform",
            lines=PROPORTIONATE_LINES,
        ),
    )
    reasons = codes(decision)
    assert "proportionate_deduction" not in reasons
    assert reasons["no_proportionate_deduction"]["citation"]["clause_id"] == "ALD-BAS-5.3"
    assert decision["pre_copay_payable"] == 15000 + 40000 + 10000 + 20000 + 5000 + 8000


@pytest.mark.spec("AC-EVA-10")
def test_a_per_condition_limit_caps_the_claim_by_version(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    add_policy(
        database, make_policy("P-9004", issue=date(2021, 6, 1), renewals=[("on_time", 0, None)] * 4)
    )
    lines = [
        line("room", 2000),
        line("associated_medical_expense", 30000),
        line("implants_devices", 30000),
        line("pharmacy_consumables", 5000),
    ]
    body = {"category": "cataract", "days": 1, "room_tariff_per_day": 2000, "lines": lines}
    v2 = evaluate(seeded, advisor, claim_body("P-9004", date(2024, 8, 1), **body))
    assert v2["claim_limit"] == 40000
    assert v2["pre_copay_payable"] == 40000
    limit = codes(v2)["claim_limit"]
    assert (limit["citation"]["clause_id"], limit["citation"]["version"]) == ("ALD-BAS-5.4", "v2")
    assert limit["amount"] == -27000
    v3 = evaluate(seeded, advisor, claim_body("P-9004", date(2025, 8, 1), **body))
    assert v3["claim_limit"] == 50000
    assert codes(v3)["claim_limit"]["citation"]["version"] == "v3"


@pytest.mark.spec("AC-EVA-11")
def test_co_pay_is_applied_last_and_rounded_down(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    add_policy(
        database,
        make_policy(
            "P-9005", plan="TEK-FAM", issue=date(2023, 6, 1), renewals=[("on_time", 0, None)] * 2
        ),
    )
    v1 = evaluate(seeded, advisor, claim_body("P-9005", date(2023, 9, 1)))
    assert v1["wording_id"] == "TEK-FAM@v1"
    assert v1["payable"] == v1["pre_copay_payable"] == 39000
    assert v1["outcome"] == "covered"
    v2 = evaluate(
        seeded,
        advisor,
        claim_body(
            "P-9005",
            date(2024, 9, 1),
            lines=[line("room", 9000), line("associated_medical_expense", 20007)],
        ),
    )
    assert v2["wording_id"] == "TEK-FAM@v2"
    assert v2["pre_copay_payable"] == 29007
    assert v2["payable"] == 29007 * 90 // 100
    co_pay = codes(v2)["co_pay"]
    assert co_pay["citation"]["clause_id"] == "TEK-FAM-5.5"
    assert co_pay["amount"] == v2["payable"] - 29007


@pytest.mark.spec("AC-EVA-12")
def test_missing_facts_give_insufficient_information(
    basic: TestClient, advisor: dict[str, str]
) -> None:
    no_category = evaluate(basic, advisor, claim_body(category=None))
    assert no_category["outcome"] == "insufficient_information"
    assert no_category["missing_information"] == ["condition_category"]
    assert no_category["payable"] == 0
    assert (
        codes(no_category)["missing_condition_category"]["citation"]["clause_id"] == "ALD-BAS-3.2"
    )

    no_billing = evaluate(
        basic, advisor, claim_body(billing_practice=None, room_tariff_per_day=8000)
    )
    assert no_billing["outcome"] == "insufficient_information"
    assert no_billing["missing_information"] == ["billing_practice"]
    assert codes(no_billing)["missing_billing_practice"]["citation"]["clause_id"] == "ALD-BAS-5.3"

    not_needed = evaluate(basic, advisor, claim_body(billing_practice=None))
    assert not_needed["outcome"] == "covered_with_limits"


@pytest.mark.spec("AC-EVA-13")
@pytest.mark.parametrize(("premium_mode", "covered"), [("annual", False), ("instalment", True)])
def test_admission_in_a_grace_gap_is_covered_only_for_instalment_premiums(
    seeded: TestClient,
    advisor: dict[str, str],
    database: Database,
    premium_mode: str,
    covered: bool,
) -> None:
    add_policy(
        database,
        make_policy(
            "P-9006",
            issue=date(2023, 6, 1),
            renewals=[("grace", 10, None)],
            premium_mode=premium_mode,
        ),
    )
    decision = evaluate(seeded, advisor, claim_body("P-9006", date(2024, 6, 5)))
    assert decision["term_no"] == 1
    if covered:
        assert decision["outcome"] == "covered_with_limits"
    else:
        assert decision["outcome"] == "not_covered"
        assert codes(decision)["grace_period"]["citation"]["clause_id"] == "ALD-BAS-6.3"


@pytest.mark.spec("AC-EVA-14")
@pytest.mark.parametrize(
    "change",
    [
        {"lines": [line("room", 0)]},
        {"lines": [line("icu", 5000)], "icu_days": 0},
        {"days": 0},
        {"room_category": "penthouse"},
    ],
)
def test_invalid_claims_are_rejected_with_field_errors(
    basic: TestClient, advisor: dict[str, str], change: dict[str, Any]
) -> None:
    response = basic.post("/coverage/evaluate", json=claim_body(**change), headers=advisor)
    assert response.status_code == 422
    problem = response.json()
    assert problem["type"] == PROBLEM + "validation-error"
    assert problem["errors"]


@pytest.mark.spec("AC-EVA-15")
def test_a_claim_outside_cover_is_rejected(basic: TestClient, advisor: dict[str, str]) -> None:
    response = basic.post(
        "/coverage/evaluate", json=claim_body(admission=date(2022, 1, 1)), headers=advisor
    )
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEM + "policy-not-in-force"
