"""Acceptance tests for cross-cutting API behaviour (spec section 4, AC-API)."""

from __future__ import annotations

import io
import json
import logging
import sys
import types
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from policy_advisor.api.app import create_app
from policy_advisor.api.auth import Caller
from policy_advisor.api.extensions import Registry
from policy_advisor.api.problems import Forbidden
from policy_advisor.settings import Settings
from policy_advisor.store.db import Database
from policy_advisor.store.tables import AuditRow
from tests.factories import claim_body, evaluate, wording_json

PROBLEM = "https://acceler.example/problems/"


@pytest.mark.spec("AC-API-01")
def test_errors_are_problem_details(seeded: TestClient, advisor: dict[str, str]) -> None:
    response = seeded.get("/policies/P-0001", headers=advisor)
    assert response.headers["content-type"] == "application/problem+json"
    problem = response.json()
    assert problem["type"] == PROBLEM + "policy-not-found"
    assert problem["status"] == 404
    assert problem["title"]
    assert "P-0001" in problem["detail"]
    assert problem["instance"] == "/policies/P-0001"
    assert problem["request_id"] == response.headers["x-request-id"]
    unknown_route = seeded.get("/nowhere", headers=advisor)
    assert unknown_route.json()["type"] == PROBLEM + "not-found"


def _audit_count(database: Database) -> int:
    with database.session() as session:
        return session.scalar(select(func.count()).select_from(AuditRow)) or 0


@pytest.mark.spec("AC-API-02")
def test_same_key_and_body_replays_the_stored_response(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    headers = {**advisor, "Idempotency-Key": "claim-42"}
    body = claim_body("P-2207", date(2025, 6, 10))
    first = seeded.post("/coverage/evaluate", json=body, headers=headers)
    reordered = json.loads(json.dumps(body, sort_keys=True))
    second = seeded.post("/coverage/evaluate", json=reordered, headers=headers)
    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert second.headers["idempotent-replayed"] == "true"
    assert "idempotent-replayed" not in first.headers
    assert _audit_count(database) == 1


@pytest.mark.spec("AC-API-03")
def test_same_key_with_a_different_body_is_rejected(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    headers = {**advisor, "Idempotency-Key": "claim-43"}
    seeded.post("/coverage/evaluate", json=claim_body("P-2207", date(2025, 6, 10)), headers=headers)
    response = seeded.post(
        "/coverage/evaluate", json=claim_body("P-2207", date(2025, 6, 11)), headers=headers
    )
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEM + "idempotency-key-reuse"
    assert _audit_count(database) == 1
    bad_key = seeded.post(
        "/coverage/evaluate",
        json=claim_body("P-2207", date(2025, 6, 10)),
        headers={**advisor, "Idempotency-Key": "x" * 256},
    )
    assert bad_key.status_code == 400
    assert bad_key.json()["type"] == PROBLEM + "invalid-idempotency-key"


@pytest.mark.spec("AC-API-04")
@pytest.mark.parametrize("header", [None, "Bearer not-a-token", "Basic abc"])
def test_requests_without_a_valid_token_are_unauthorized(
    seeded: TestClient, header: str | None
) -> None:
    headers = {"Authorization": header} if header else {}
    response = seeded.get("/policies/P-2207", headers=headers)
    assert response.status_code == 401
    assert response.json()["type"] == PROBLEM + "unauthorized"
    assert response.headers["www-authenticate"] == "Bearer"
    assert seeded.get("/healthz").status_code == 200


@pytest.mark.spec("AC-API-05")
def test_every_response_carries_a_request_id_that_the_logs_use(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    handler = next(h for h in logging.getLogger().handlers if h.get_name() == "policy_advisor.json")
    assert isinstance(handler, logging.StreamHandler)
    buffer = io.StringIO()
    previous = handler.setStream(buffer)
    try:
        given = seeded.get("/healthz", headers={"X-Request-ID": "trace-123"})
        made = seeded.get("/healthz", headers={"X-Request-ID": "bad id with spaces"})
    finally:
        handler.setStream(previous)
    assert given.headers["x-request-id"] == "trace-123"
    assert made.headers["x-request-id"] != "bad id with spaces"
    lines = [json.loads(line) for line in buffer.getvalue().splitlines()]
    request_lines = [entry for entry in lines if entry["message"] == "request"]
    assert {entry["request_id"] for entry in request_lines} == {
        "trace-123",
        made.headers["x-request-id"],
    }
    assert all(entry["path"] == "/healthz" and entry["status"] == 200 for entry in request_lines)


@pytest.mark.spec("AC-API-06")
def test_liveness_and_readiness(seeded: TestClient) -> None:
    assert seeded.get("/healthz").json() == {"status": "ok"}
    ready = seeded.get("/readyz")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "checks": {"database": True}}
    registry: Registry = seeded.app.state.registry  # type: ignore[attr-defined]
    registry.readiness_checks["vector_store"] = lambda: False
    not_ready = seeded.get("/readyz")
    assert not_ready.status_code == 503
    assert not_ready.json()["checks"] == {"database": True, "vector_store": False}


@pytest.mark.spec("AC-API-07")
def test_policy_guards_run_before_every_policy_read(
    seeded: TestClient, customer: dict[str, str], advisor: dict[str, str]
) -> None:
    def entitled_only(caller: Caller, policy_id: str) -> None:
        if policy_id not in caller.entitled_policy_ids:
            raise Forbidden(f"{caller.caller_id} may not read {policy_id}")

    decision = evaluate(seeded, advisor, claim_body("P-2207", date(2025, 6, 10)))
    seeded.app.state.registry.policy_guards.append(entitled_only)  # type: ignore[attr-defined]
    entitled = set(_caller("customer-C-0007")["entitled_policy_ids"])
    other = next(p for p in _caller("advisor-01")["entitled_policy_ids"] if p not in entitled)
    denied = [
        seeded.get(f"/policies/{other}", headers=customer),
        seeded.get(f"/policies/{other}/clauses", params={"as_of": "2025-06-10"}, headers=customer),
        seeded.post(
            "/coverage/evaluate", json=claim_body(other, date(2025, 6, 10)), headers=customer
        ),
    ]
    for response in denied:
        assert response.status_code == 403
        assert response.json()["type"] == PROBLEM + "forbidden"
    own = seeded.get("/policies/P-2207", headers=customer)
    assert own.status_code == 200
    assert "P-2207" not in _caller("advisor-01")["entitled_policy_ids"]
    # A denied audit read looks exactly like an unknown decision id, so the audit routes do
    # not reveal which decisions exist.
    unknown = "00000000-0000-0000-0000-000000000000"
    denied_read = seeded.get(f"/audit/{decision['decision_id']}", headers=advisor)
    denied_replay = seeded.post(f"/audit/{decision['decision_id']}/replay", headers=advisor)
    missing_read = seeded.get(f"/audit/{unknown}", headers=advisor)
    for response in (denied_read, denied_replay, missing_read):
        assert response.status_code == 404
        assert response.json()["type"] == PROBLEM + "decision-not-found"
        assert response.json()["title"] == missing_read.json()["title"]


def _caller(caller_id: str) -> dict[str, Any]:
    callers = json.loads(Path("corpus/out/callers.json").read_text(encoding="utf-8"))["callers"]
    return next(c for c in callers if c["caller_id"] == caller_id)


@pytest.mark.spec("AC-API-08")
def test_only_publishers_ingest_wordings(
    client: TestClient,
    customer: dict[str, str],
    advisor: dict[str, str],
    publisher: dict[str, str],
) -> None:
    document = wording_json("ALD-BAS", "v1")
    for caller in (customer, advisor):
        response = client.post("/wordings", json=document, headers=caller)
        assert response.status_code == 403
        assert response.json()["type"] == PROBLEM + "forbidden"
    assert client.post("/wordings", json=document, headers=publisher).status_code == 201


@pytest.mark.spec("AC-API-09")
def test_extensions_that_exist_are_registered_and_missing_ones_skipped(
    app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    module = types.ModuleType("policy_advisor_test_extension")

    def register(app: FastAPI, registry: Registry) -> None:
        calls.append(app.title)
        registry.readiness_checks["extension"] = lambda: True

    module.register = register  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "policy_advisor_test_extension", module)
    app = create_app(
        app_settings,
        extensions=["policy_advisor.not_built_yet.api", "policy_advisor_test_extension"],
    )
    assert calls == ["policy-advisor-assist"]
    assert app.state.extensions == ["policy_advisor_test_extension"]
    with TestClient(app) as client:
        assert client.get("/readyz").json()["checks"]["extension"] is True
