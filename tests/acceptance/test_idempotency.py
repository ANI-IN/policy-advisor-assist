"""Idempotency-Key under concurrency, failure, expiry and changed entitlement (AC-API-02, -10).

Also: 405 problems carry ``Allow`` (AC-API-01).
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from policy_advisor.api.app import create_app
from policy_advisor.api.auth import Caller
from policy_advisor.api.idempotency import Claimed, IdempotencyStore
from policy_advisor.api.middleware import _request_hash
from policy_advisor.api.problems import Forbidden
from policy_advisor.settings import Settings
from policy_advisor.store.db import Database
from policy_advisor.store.seed import seed_database
from policy_advisor.store.tables import AuditRow, IdempotencyRow
from tests.factories import CORPUS, claim_body

PROBLEM = "https://acceler.example/problems/"


def _count(database: Database, table: Any) -> int:
    with database.session() as session:
        return session.scalar(select(func.count()).select_from(table)) or 0


def _scope(caller_id: str, path: str, key: str) -> str:
    return hashlib.sha256("\0".join([caller_id, "POST", path, key]).encode()).hexdigest()


@pytest.mark.spec("AC-API-10")
def test_concurrent_requests_with_one_key_run_once(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    """Six identical requests at once: one runs, the rest replay it or are told it is running."""
    headers = {**advisor, "Idempotency-Key": "race-1"}
    body = claim_body("P-2207", date(2025, 6, 10))
    barrier = threading.Barrier(6)
    responses: list[Any] = []
    lock = threading.Lock()

    def send() -> None:
        barrier.wait()
        response = seeded.post("/coverage/evaluate", json=body, headers=headers)
        with lock:
            responses.append(response)

    threads = [threading.Thread(target=send) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert len(responses) == 6
    ok = [r for r in responses if r.status_code == 200]
    busy = [r for r in responses if r.status_code == 409]
    assert len(ok) + len(busy) == 6, [r.status_code for r in responses]
    assert len({r.json()["decision_id"] for r in ok}) == 1
    assert sum("idempotent-replayed" not in r.headers for r in ok) <= 1
    for response in busy:
        assert response.json()["type"] == PROBLEM + "idempotency-request-in-progress"
    assert _count(database, AuditRow) == 1
    after = seeded.post("/coverage/evaluate", json=body, headers=headers)
    assert after.headers["idempotent-replayed"] == "true"
    assert after.json()["decision_id"] in {r.json()["decision_id"] for r in ok}


@pytest.mark.spec("AC-API-10")
def test_a_key_still_running_answers_409_in_progress(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    body = claim_body("P-2207", date(2025, 6, 10))
    store = IdempotencyStore(database, timedelta(days=1))
    claimed = store.claim(
        _scope("advisor-01", "/coverage/evaluate", "slow-1"),
        caller_id="advisor-01",
        method="POST",
        path="/coverage/evaluate",
        request_hash=_request_hash(json.dumps(body).encode()),
    )
    assert isinstance(claimed, Claimed)
    response = seeded.post(
        "/coverage/evaluate", json=body, headers={**advisor, "Idempotency-Key": "slow-1"}
    )
    assert response.status_code == 409
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"] == PROBLEM + "idempotency-request-in-progress"
    assert response.headers["retry-after"] == "1"
    assert _count(database, AuditRow) == 0


@pytest.mark.spec("AC-API-10")
def test_a_failed_request_releases_its_key(
    seeded: TestClient, advisor: dict[str, str], database: Database
) -> None:
    headers = {**advisor, "Idempotency-Key": "retry-me"}
    missing = seeded.post(
        "/coverage/evaluate", json=claim_body("P-0001", date(2025, 6, 10)), headers=headers
    )
    assert missing.status_code == 404
    assert _count(database, IdempotencyRow) == 0
    retried = seeded.post(
        "/coverage/evaluate", json=claim_body("P-2207", date(2025, 6, 10)), headers=headers
    )
    assert retried.status_code == 200
    assert "idempotent-replayed" not in retried.headers


@pytest.mark.spec("AC-API-10")
def test_a_replay_runs_the_policy_guards_again(seeded: TestClient, advisor: dict[str, str]) -> None:
    headers = {**advisor, "Idempotency-Key": "entitled-then-not"}
    body = claim_body("P-2207", date(2025, 6, 10))
    assert seeded.post("/coverage/evaluate", json=body, headers=headers).status_code == 200

    def revoked(caller: Caller, policy_id: str) -> None:
        raise Forbidden(f"{caller.caller_id} no longer holds {policy_id}")

    seeded.app.state.registry.policy_guards.append(revoked)  # type: ignore[attr-defined]
    replay = seeded.post("/coverage/evaluate", json=body, headers=headers)
    assert replay.status_code == 403
    assert replay.json()["type"] == PROBLEM + "forbidden"
    assert "idempotent-replayed" not in replay.headers


@pytest.mark.spec("AC-API-10")
def test_an_audit_replay_runs_the_policy_guards_again(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    decided = seeded.post(
        "/coverage/evaluate", json=claim_body("P-2207", date(2025, 6, 10)), headers=advisor
    ).json()
    path = f"/audit/{decided['decision_id']}/replay"
    headers = {**advisor, "Idempotency-Key": "audit-entitled-then-not"}
    assert seeded.post(path, headers=headers).status_code == 200

    def revoked(caller: Caller, policy_id: str) -> None:
        raise Forbidden(f"{caller.caller_id} no longer holds {policy_id}")

    seeded.app.state.registry.policy_guards.append(revoked)  # type: ignore[attr-defined]
    replay = seeded.post(path, headers=headers)
    assert replay.status_code == 404
    assert replay.json()["type"] == PROBLEM + "decision-not-found"
    assert "idempotent-replayed" not in replay.headers


@pytest.fixture
def short_ttl_client(app_settings: Settings, database: Database) -> Iterator[TestClient]:
    settings = app_settings.model_copy(update={"idempotency_ttl_seconds": 60})
    with TestClient(create_app(settings, extensions=())) as client:
        seed_database(database, CORPUS)
        yield client


@pytest.mark.spec("AC-API-10")
def test_an_expired_key_runs_the_request_again(
    short_ttl_client: TestClient, advisor: dict[str, str], database: Database
) -> None:
    headers = {**advisor, "Idempotency-Key": "old-key"}
    body = claim_body("P-2207", date(2025, 6, 10))
    first = short_ttl_client.post("/coverage/evaluate", json=body, headers=headers).json()
    with database.engine.begin() as connection:
        connection.execute(
            update(IdempotencyRow).values(created_at=datetime.now(UTC) - timedelta(seconds=61))
        )
    again = short_ttl_client.post("/coverage/evaluate", json=body, headers=headers)
    assert again.status_code == 200
    assert "idempotent-replayed" not in again.headers
    assert again.json()["decision_id"] != first["decision_id"]
    replayed = short_ttl_client.post("/coverage/evaluate", json=body, headers=headers)
    assert replayed.json()["decision_id"] == again.json()["decision_id"]


@pytest.mark.spec("AC-API-01")
def test_method_not_allowed_names_the_allowed_methods(
    seeded: TestClient, advisor: dict[str, str]
) -> None:
    response = seeded.get("/coverage/evaluate", headers=advisor)
    assert response.status_code == 405
    assert response.json()["type"] == PROBLEM + "method-not-allowed"
    assert response.headers["allow"] == "POST"
