"""Acceptance tests for audit records and replay (spec section 4, AC-AUD, ticket T4)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.api.testing import auth_headers
from policy_advisor.store.db import Database
from policy_advisor.store.seed import seed_demo_decision
from policy_advisor.store.tables import AuditRow
from tests.factories import CORPUS, claim_body, evaluate, wording_json

PROBLEM = "https://acceler.example/problems/"
AADHAAR_FORMAT = "2345 6789 0124"


@pytest.mark.spec("AC-AUD-01")
def test_every_decision_writes_an_audit_record(seeded: TestClient, advisor: dict[str, str]) -> None:
    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10)))
    record = seeded.get(f"/audit/{decision['decision_id']}", headers=advisor).json()
    assert record["decision_id"] == decision["decision_id"]
    assert record["caller_id"] == "advisor-01"
    assert record["claim"]["policy_id"] == "P-2207"
    assert record["resolution"]["wording_id"] == "ALD-BAS@v2"
    assert record["resolution"]["endorsements_applied"] == [
        "END-ALD-BAS-2024-01",
        "END-ALD-BAS-2024-02",
    ]
    assert all(len(c["content_hash"]) == 64 for c in record["clauses"])
    assert record["decision"]["payable"] == decision["payable"]
    assert [step["step"] for step in record["decision"]["trace"]][-1] == "co_pay"


@pytest.mark.spec("AC-AUD-02")
def test_claim_notes_never_reach_the_audit_record(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    body = claim_body(
        "P-2207", date(2025, 6, 10), notes=f"Identity documents seen: Aadhaar {AADHAAR_FORMAT}."
    )
    decision = evaluate(seeded, advisor, body)
    response = seeded.get(f"/audit/{decision['decision_id']}", headers=advisor)
    assert "notes" not in response.json()["claim"]
    assert AADHAAR_FORMAT not in response.text


def _amended_alder_basic() -> list[dict[str, Any]]:
    """A later version v4 and a new endorsement to v2 that starts mid-term for P-2207."""
    v4 = {
        **wording_json("ALD-BAS", "v3"),
        "version": "v4",
        "effective_from": "2026-04-01",
        "endorsements": [],
    }
    v4["clauses"] = [
        {**c, "params": {"rule": "co_pay", "percent": 20}} if c["clause_id"] == "ALD-BAS-5.5" else c
        for c in v4["clauses"]
    ]
    co_pay_clause = next(c for c in v4["clauses"] if c["clause_id"] == "ALD-BAS-5.5")
    v2 = wording_json("ALD-BAS", "v2")
    endorsement = {
        "endorsement_id": "END-ALD-BAS-2025-07",
        "title": "Co-payment raised",
        "text": "With effect from 1 June 2025 clause 5.5 is replaced.",
        "effective_from": "2025-06-01",
        "operation": "replace",
        "target_clause_id": "ALD-BAS-5.5",
        "clauses": [co_pay_clause],
    }
    return [v4, {**v2, "endorsements": [*v2["endorsements"], endorsement]}]


@pytest.mark.spec("AC-AUD-03")
def test_replay_matches_after_later_versions_and_endorsements(
    seeded: TestClient, advisor: dict[str, str], publisher: dict[str, str]
) -> None:
    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10)))
    for document in _amended_alder_basic():
        assert seeded.post("/wordings", json=document, headers=publisher).status_code == 201
    replay = seeded.post(f"/audit/{decision['decision_id']}/replay", headers=advisor).json()
    assert replay["matches"] is True
    assert replay["differences"] == []
    assert replay["changed_clauses"] == []
    assert replay["replayed_payable"] == decision["payable"]


@pytest.mark.spec("AC-AUD-04")
def test_an_unknown_decision_is_not_found(seeded: TestClient, advisor: dict[str, str]) -> None:
    for response in (
        seeded.get("/audit/00000000-0000-0000-0000-000000000000", headers=advisor),
        seeded.post("/audit/00000000-0000-0000-0000-000000000000/replay", headers=advisor),
    ):
        assert response.status_code == 404
        assert response.json()["type"] == PROBLEM + "decision-not-found"


@pytest.mark.spec("AC-AUD-05")
def test_registered_audit_redactors_run_before_storage(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    def mask_descriptions(record: dict[str, Any]) -> dict[str, Any]:
        for item in record["claim"]["line_items"]:
            item["description"] = "masked"
        return record

    seeded.app.state.registry.audit_redactors.append(mask_descriptions)  # type: ignore[attr-defined]
    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10)))
    record = seeded.get(f"/audit/{decision['decision_id']}", headers=advisor).json()
    assert {item["description"] for item in record["claim"]["line_items"]} == {"masked"}


@pytest.mark.spec("AC-AUD-05")
def test_audit_redactors_cannot_change_engine_inputs(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    """Redaction touches free text only; a redactor that rewrites an engine input, or a
    structural part of the record, is undone before the record is stored."""

    def rewrite_everything(record: dict[str, Any]) -> dict[str, Any]:
        record["claim"]["room_category"] = "general_ward"
        record["claim"]["line_items"][0]["amount"] = 1
        record["resolution"]["wording_id"] = "redacted"
        return record

    seeded.app.state.registry.audit_redactors.append(rewrite_everything)  # type: ignore[attr-defined]
    body = claim_body("P-2207", date(2025, 6, 10), room_category="deluxe")
    decision = evaluate(seeded, advisor, body)
    record = seeded.get(f"/audit/{decision['decision_id']}", headers=advisor).json()
    assert record["claim"]["room_category"] == "deluxe"
    assert record["claim"]["line_items"][0]["amount"] == body["line_items"][0]["amount"]
    assert record["resolution"]["wording_id"] == "ALD-BAS@v2"
    replay = seeded.post(f"/audit/{decision['decision_id']}/replay", headers=advisor).json()
    assert replay["matches"] is True


@pytest.mark.spec("AC-AUD-06")
def test_replay_reports_a_decision_that_no_longer_reproduces(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10)))
    with database.engine.begin() as connection:
        connection.exec_driver_sql(
            'UPDATE clauses SET params = \'{"rule": "co_pay", "percent": 50}\' '
            "WHERE wording_id = 'ALD-BAS@v2' AND clause_id = 'ALD-BAS-5.5'"
        )
    replay = seeded.post(f"/audit/{decision['decision_id']}/replay", headers=advisor).json()
    assert replay["matches"] is False
    assert "payable" in replay["differences"]
    assert {
        "clause_id": "ALD-BAS-5.5",
        "version": "v2",
        "wording_id": "ALD-BAS@v2",
        "endorsement_id": None,
    } in replay["changed_clauses"]


@pytest.mark.spec("AC-AUD-03")
def test_the_seeded_three_month_old_decision_survives_a_later_endorsement(
    seeded: TestClient, publisher: dict[str, str], database: Database
) -> None:
    assert seed_demo_decision(database, CORPUS)
    assert not seed_demo_decision(database, CORPUS)
    demo = json.loads((CORPUS / "demo" / "audit_decision.json").read_text(encoding="utf-8"))
    advisor_02 = auth_headers("advisor", 1, CORPUS)
    record = seeded.get(f"/audit/{demo['decision_id']}", headers=advisor_02).json()
    assert record["recorded_at"].startswith("2026-09-01")
    assert record["resolution"]["wording_id"] == "ALD-BAS@v3"

    document = json.loads(
        (CORPUS / "demo" / "endorsement_after_audit.json").read_text(encoding="utf-8")
    )
    published = seeded.post("/wordings", json=document, headers=publisher)
    assert published.status_code == 201
    assert published.json()["created"] is False
    assert published.json()["endorsements_created"] == ["END-ALD-BAS-2026-01"]
    replay = seeded.post(f"/audit/{demo['decision_id']}/replay", headers=advisor_02).json()
    assert replay["matches"] is True
    assert replay["changed_clauses"] == []


#: A PAN-format string (synthetic) and the placeholder the Section 5 redactor puts in its place.
PAN_FORMAT = "ABCPE1234F"
PAN_PLACEHOLDER = "[PAN REDACTED]"


def _redact_pan(record: dict[str, Any]) -> dict[str, Any]:
    """A redactor shaped like Section 5's: the placeholder is longer than what it replaces."""
    return json.loads(json.dumps(record).replace(PAN_FORMAT, PAN_PLACEHOLDER))


@pytest.mark.spec("AC-AUD-07")
def test_replay_survives_a_redaction_that_lengthens_a_description(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    description = f"Implant, invoice ref {PAN_FORMAT} "
    description += "x" * (199 - len(description))
    assert len(description) == 199
    lines = [
        {"kind": "room", "description": "Room, 3 days", "amount": 9000},
        {"kind": "implants_devices", "description": description, "amount": 40000},
    ]
    seeded.app.state.registry.audit_redactors.append(_redact_pan)  # type: ignore[attr-defined]
    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10), lines=lines))
    record = seeded.get(f"/audit/{decision['decision_id']}", headers=advisor)
    assert PAN_FORMAT not in record.text
    stored = record.json()["claim"]["line_items"][1]["description"]
    assert PAN_PLACEHOLDER in stored
    assert len(stored) > 200
    replay = seeded.post(f"/audit/{decision['decision_id']}/replay", headers=advisor)
    assert replay.status_code == 200, replay.text
    assert replay.json()["matches"] is True


@pytest.mark.spec("AC-AUD-07")
def test_a_record_that_no_longer_validates_is_not_replayable(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10)))
    with database.session() as session, session.begin():
        row = session.get(AuditRow, decision["decision_id"])
        assert row is not None
        row.record = {**row.record, "claim": {**row.record["claim"], "days": 0}}
    replay = seeded.post(f"/audit/{decision['decision_id']}/replay", headers=advisor)
    assert replay.status_code == 422
    assert replay.headers["content-type"] == "application/problem+json"
    assert replay.json()["type"] == PROBLEM + "audit-not-replayable"
    assert "days" in replay.json()["detail"]
