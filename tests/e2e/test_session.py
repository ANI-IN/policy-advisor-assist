"""The ``make e2e`` session, run in process against every feature this tree has."""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from policy_advisor.store.db import Database
from scripts.e2e import run_session, stage_denials, stage_ingest
from tests.e2e.conftest import in_process_context

pytestmark = pytest.mark.slow


def test_the_session_passes_for_every_feature_present(
    session_app: tuple[TestClient, Database],
) -> None:
    client, database = session_app
    lines: list[str] = []
    results = run_session(in_process_context(client, database), echo=lines.append)
    failed = [f"{r.name}: {r.detail}" for r in results if r.status == "FAIL"]
    assert not failed, "\n".join(lines)
    assert {r.name for r in results if r.status == "PASS"} >= {
        "ingest",
        "resolve",
        "evaluate",
        "audit and replay",
        "denials",
    }


def test_the_cross_customer_matrix_reports_a_leak_when_nothing_enforces_entitlement(
    session_app: tuple[TestClient, Database],
) -> None:
    client, database = session_app
    context = in_process_context(client, database)
    if context.features.security:
        pytest.skip("this tree enforces entitlement; the leak cannot be shown here")
    stage_ingest(context)
    context.features = dataclasses.replace(context.features, security=True)
    with pytest.raises(Exception, match="cross-customer reads succeeded"):
        stage_denials(context)


def test_the_matrix_passes_once_a_policy_guard_checks_entitlement(
    session_app: tuple[TestClient, Database],
) -> None:
    client, database = session_app
    context = in_process_context(client, database)
    # Keyed on the Section 5 wiring, not on any route: until security/wiring.py registers a
    # policy guard, every caller reads every policy and make xcustomer is the check that shows
    # it (a route that skips the guards, such as the portability PR's, is Section 5's finding).
    if not context.features.security:
        pytest.skip("no policy guard is registered yet (Section 5 wires it); make xcustomer is red")
    stage_ingest(context)
    detail = stage_denials(context)
    assert "0 of" in detail
    assert "PII scan 0 matches" in detail
