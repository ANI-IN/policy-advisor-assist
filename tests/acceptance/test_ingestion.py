"""Acceptance tests for POST /wordings (spec section 4, AC-ING, ticket T1)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from policy_advisor.store.db import Database
from policy_advisor.store.tables import ClauseRow, EndorsementRow, WordingRow
from tests.factories import wording_json

PROBLEM = "https://acceler.example/problems/"


def _body(plan: str = "ALD-BAS", version: str = "v2", **changes: Any) -> dict[str, Any]:
    return {**wording_json(plan, version), **changes}


def _counts(database: Database) -> tuple[int, int, int]:
    with database.session() as session:
        return tuple(  # type: ignore[return-value]
            session.scalar(select(func.count()).select_from(table)) or 0
            for table in (WordingRow, ClauseRow, EndorsementRow)
        )


@pytest.mark.spec("AC-ING-01")
def test_new_wording_is_stored_with_its_id_and_hash(
    client: TestClient, publisher: dict[str, str], database: Database
) -> None:
    body = _body()
    response = client.post("/wordings", json=body, headers=publisher)
    assert response.status_code == 201
    data = response.json()
    assert data["wording_id"] == "ALD-BAS@v2"
    assert len(data["content_hash"]) == 64
    assert data["created"] is True
    assert data["endorsements_created"] == ["END-ALD-BAS-2024-01", "END-ALD-BAS-2024-02"]
    assert _counts(database) == (1, len(body["clauses"]), 2)


@pytest.mark.spec("AC-ING-02")
@pytest.mark.spec("INV-4")
def test_identical_content_is_a_no_op(
    client: TestClient, publisher: dict[str, str], database: Database
) -> None:
    first = client.post("/wordings", json=_body(), headers=publisher).json()
    before = _counts(database)
    again = client.post("/wordings", json=_body(), headers=publisher)
    assert again.status_code == 200
    data = again.json()
    assert data["created"] is False
    assert data["endorsements_created"] == []
    assert data["endorsements_unchanged"] == ["END-ALD-BAS-2024-01", "END-ALD-BAS-2024-02"]
    assert data["content_hash"] == first["content_hash"]
    assert _counts(database) == before


@pytest.mark.spec("AC-ING-03")
def test_changed_content_under_a_stored_version_is_a_conflict(
    client: TestClient, publisher: dict[str, str], database: Database
) -> None:
    client.post("/wordings", json=_body(), headers=publisher)
    changed = _body()
    changed["clauses"] = [dict(c) for c in changed["clauses"]]
    changed["clauses"][1]["text"] = "Edited in place."
    response = client.post("/wordings", json=changed, headers=publisher)
    assert response.status_code == 409
    assert response.json()["type"] == PROBLEM + "wording-version-conflict"
    with database.session() as session:
        stored = session.scalars(
            select(ClauseRow.text).where(ClauseRow.clause_id == changed["clauses"][1]["clause_id"])
        ).one()
    assert stored != "Edited in place."


@pytest.mark.spec("AC-ING-04")
def test_a_bad_endorsement_leaves_nothing_behind(
    client: TestClient, publisher: dict[str, str], database: Database
) -> None:
    body = _body()
    bad = dict(body["endorsements"][1])
    bad["endorsement_id"] = "END-ALD-BAS-2024-09"
    bad["target_clause_id"] = "ALD-BAS-9.9"
    bad["clauses"] = [{**bad["clauses"][0], "clause_id": "ALD-BAS-9.9"}]
    body["endorsements"] = [*body["endorsements"], bad]
    response = client.post("/wordings", json=body, headers=publisher)
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEM + "invalid-endorsement"
    assert _counts(database) == (0, 0, 0)


@pytest.mark.spec("AC-ING-05")
def test_a_new_endorsement_is_appended_and_nothing_else_changes(
    client: TestClient, publisher: dict[str, str], database: Database
) -> None:
    body = _body()
    first_only = {**body, "endorsements": body["endorsements"][:1]}
    client.post("/wordings", json=first_only, headers=publisher)
    with database.session() as session:
        clause_ids_before = list(session.scalars(select(ClauseRow.id).order_by(ClauseRow.id)))
    response = client.post("/wordings", json=body, headers=publisher)
    assert response.status_code == 201
    data = response.json()
    assert data["created"] is False
    assert data["endorsements_created"] == ["END-ALD-BAS-2024-02"]
    assert data["endorsements_unchanged"] == ["END-ALD-BAS-2024-01"]
    with database.session() as session:
        assert (
            list(session.scalars(select(ClauseRow.id).order_by(ClauseRow.id))) == clause_ids_before
        )


@pytest.mark.spec("AC-ING-06")
@pytest.mark.parametrize(
    "mutation",
    ["duplicate_id", "unknown_parent", "foreign_clause", "rule_on_wrong_kind"],
)
def test_a_malformed_clause_tree_is_rejected(
    client: TestClient, publisher: dict[str, str], database: Database, mutation: str
) -> None:
    body = _body()
    clauses = [dict(c) for c in body["clauses"]]
    if mutation == "duplicate_id":
        clauses.append(dict(clauses[0]))
    elif mutation == "unknown_parent":
        clauses[1]["parent_id"] = "ALD-BAS-99"
    elif mutation == "foreign_clause":
        clauses[1]["clause_id"] = "TEK-FAM-1.1"
    else:
        clauses[1]["params"] = {"rule": "co_pay", "percent": 5}
    response = client.post("/wordings", json={**body, "clauses": clauses}, headers=publisher)
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEM + "validation-error"
    assert _counts(database) == (0, 0, 0)


@pytest.mark.spec("AC-ING-07")
def test_a_version_must_start_after_the_latest_stored_version(
    client: TestClient, publisher: dict[str, str]
) -> None:
    assert (
        client.post("/wordings", json=_body("ALD-BAS", "v2"), headers=publisher).status_code == 201
    )
    response = client.post("/wordings", json=_body("ALD-BAS", "v1"), headers=publisher)
    assert response.status_code == 409
    assert response.json()["type"] == PROBLEM + "version-out-of-order"
    assert (
        client.post("/wordings", json=_body("ALD-BAS", "v3"), headers=publisher).status_code == 201
    )
