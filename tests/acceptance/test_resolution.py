"""Acceptance tests for GET /policies/{id}/clauses (spec section 4, AC-RES, ticket T2).

P-2207 is the corpus story policy: Alder Basic issued 15 March 2024, renewed on time.
Version v3 took effect on 1 April 2025, two weeks after its second term started.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.store.db import Database
from tests.factories import add_policy, make_policy

PROBLEM = "https://acceler.example/problems/"


def _clauses(client: TestClient, headers: dict[str, str], policy_id: str, as_of: str) -> Any:
    return client.get(f"/policies/{policy_id}/clauses", params={"as_of": as_of}, headers=headers)


def _by_id(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["clause_id"]: c for c in data["clauses"]}


@pytest.mark.spec("AC-RES-01")
def test_as_of_is_required(seeded: TestClient, advisor: dict[str, str]) -> None:
    response = seeded.get("/policies/P-2207/clauses", headers=advisor)
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEM + "validation-error"


@pytest.mark.spec("AC-RES-02")
def test_the_version_in_force_at_term_start_governs(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    data = _clauses(seeded, advisor, "P-2207", "2025-06-10").json()
    assert data["term"]["term_no"] == 2
    assert data["term"]["start"] == "2025-03-15"
    assert data["wording_id"] == "ALD-BAS@v2"
    assert data["version"] == "v2"
    later = _clauses(seeded, advisor, "P-2207", "2026-04-01").json()
    assert later["wording_id"] == "ALD-BAS@v3"


@pytest.mark.spec("AC-RES-03")
def test_a_mid_term_endorsement_waits_for_the_next_term(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    first_term = _clauses(seeded, advisor, "P-2207", "2024-08-01").json()
    assert first_term["term"]["term_no"] == 1
    assert first_term["endorsements_applied"] == []
    exception = _by_id(first_term)["ALD-BAS-4.5.1"]
    assert exception["endorsement_id"] is None
    assert "reconstruction_after_burns" not in exception["params"]["categories"]


@pytest.mark.spec("AC-RES-04")
def test_endorsements_apply_in_effective_date_order(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    data = _clauses(seeded, advisor, "P-2207", "2025-06-10").json()
    assert data["endorsements_applied"] == ["END-ALD-BAS-2024-01", "END-ALD-BAS-2024-02"]
    cataract = _by_id(data)["ALD-BAS-5.4"]
    assert cataract["params"]["cap"] == 45000
    assert cataract["endorsement_id"] == "END-ALD-BAS-2024-02"


@pytest.mark.spec("AC-RES-05")
def test_replacing_an_exception_leaves_the_exclusion_in_force(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    clauses = _by_id(_clauses(seeded, advisor, "P-2207", "2025-06-10").json())
    exclusion = clauses["ALD-BAS-4.5"]
    assert exclusion["kind"] == "exclusion"
    assert exclusion["params"]["code"] == "Excl08"
    assert exclusion["endorsement_id"] is None
    exception = clauses["ALD-BAS-4.5.1"]
    assert exception["parent_id"] == "ALD-BAS-4.5"
    assert exception["endorsement_id"] == "END-ALD-BAS-2024-01"
    assert "reconstruction_after_burns" in exception["params"]["categories"]
    assert "cosmetic_surgery" not in exception["params"]["categories"]


@pytest.mark.spec("AC-RES-06")
def test_a_date_in_a_grace_gap_resolves_to_the_earlier_term(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    add_policy(
        database, make_policy("P-9001", issue=date(2023, 6, 1), renewals=[("grace", 10, None)])
    )
    data = _clauses(seeded, advisor, "P-9001", "2024-06-05").json()
    assert data["in_grace_gap"] is True
    assert data["term"]["term_no"] == 1


@pytest.mark.spec("AC-RES-07")
@pytest.mark.parametrize("as_of", ["2023-05-31", "2024-06-20"])
def test_a_date_outside_cover_is_not_in_force(
    seeded: TestClient, advisor: dict[str, str], database: Database, as_of: str
) -> None:
    add_policy(
        database, make_policy("P-9001", issue=date(2023, 6, 1), renewals=[("late", 45, None)])
    )
    response = _clauses(seeded, advisor, "P-9001", as_of)
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEM + "policy-not-in-force"


@pytest.mark.spec("AC-RES-08")
def test_an_unknown_policy_is_not_found(seeded: TestClient, advisor: dict[str, str]) -> None:
    response = _clauses(seeded, advisor, "P-0001", "2025-01-01")
    assert response.status_code == 404
    assert response.json()["type"] == PROBLEM + "policy-not-found"
    assert seeded.get("/policies/P-0001", headers=advisor).status_code == 404


@pytest.mark.spec("AC-RES-09")
def test_every_clause_carries_its_provenance(seeded: TestClient, advisor: dict[str, str]) -> None:
    data = _clauses(seeded, advisor, "P-2207", "2025-06-10").json()
    assert data["clauses"]
    for clause in data["clauses"]:
        assert clause["version"] == "v2"
        assert clause["wording_id"] == "ALD-BAS@v2"
        assert "endorsement_id" in clause
    policy = seeded.get("/policies/P-2207", headers=advisor).json()
    assert [t["start"] for t in policy["terms"]] == ["2024-03-15", "2025-03-15", "2026-03-15"]
