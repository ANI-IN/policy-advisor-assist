"""Entitlement: the guard, its registration, and the route-prefix middleware.

The Section 5 modules are imported inside the tests: in the section 5 lab workspace the guard
and the wiring are not written yet, and tests/security/conftest.py skips these tests there
with a reason.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.api.auth import Caller
from policy_advisor.api.problems import Forbidden
from policy_advisor.security.controls import ALL_ON
from policy_advisor.security.redaction import PiiLogFilter, redact_audit_record
from tests.conftest import CORPUS
from tests.security.conftest import PORTABILITY, SECURITY, bearer


def _term_start(policy_id: str) -> str:
    policies = json.loads((CORPUS / "policies.json").read_text(encoding="utf-8"))["policies"]
    return next(p for p in policies if p["policy_id"] == policy_id)["terms"][-1]["start"]


def _first(callers: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    return next(c for c in callers if c["kind"] == kind)


def _foreign(caller: dict[str, Any], callers: list[dict[str, Any]]) -> str:
    """A real policy id the caller is not entitled to."""
    mine = set(caller["entitled_policy_ids"])
    return next(p for c in callers for p in c["entitled_policy_ids"] if p not in mine)


def test_guard_allows_entitled_and_denies_everything_else() -> None:
    from policy_advisor.security.entitlement import entitlement_guard

    caller = Caller("t", "customer-X", "customer", "X", frozenset({"P-2114"}))
    entitlement_guard(caller, "P-2114")
    with pytest.raises(Forbidden):
        entitlement_guard(caller, "P-2115")
    with pytest.raises(Forbidden):
        entitlement_guard(caller, "P-9999")  # unknown ids get the same answer


def test_wiring_registers_every_b5_hook(secured: TestClient) -> None:
    from policy_advisor.security import wiring
    from policy_advisor.security.advisor_hooks import redact_draft
    from policy_advisor.security.entitlement import entitlement_guard

    registry = secured.app.state.registry  # type: ignore[attr-defined]
    assert entitlement_guard in registry.policy_guards
    assert any(isinstance(f, PiiLogFilter) for f in registry.log_filters)
    assert redact_audit_record in registry.audit_redactors
    assert secured.app.state.advisor_controls == ALL_ON  # type: ignore[attr-defined]
    assert wiring.ADVISOR_CONTROLS.architectural
    advisor = getattr(secured.app.state, "advisor", None)  # type: ignore[attr-defined]
    if advisor is not None:
        assert redact_draft in advisor.output_checks


def test_policy_id_from_path() -> None:
    from policy_advisor.security.entitlement import policy_id_from_path

    assert policy_id_from_path("/policies/P-2101") == "P-2101"
    assert policy_id_from_path("/policies/P-2101/portability-credit") == "P-2101"
    assert policy_id_from_path("/policies") is None
    assert policy_id_from_path("/coverage/evaluate") is None


@pytest.mark.parametrize("kind", ["advisor", "customer"])
def test_own_policy_200_other_policy_403(
    secured: TestClient, callers: list[dict[str, Any]], kind: str
) -> None:
    caller = _first(callers, kind)
    own = caller["entitled_policy_ids"][0]
    other = _foreign(caller, callers)
    for suffix in ("", "/clauses?as_of={start}"):
        mine = secured.get(
            f"/policies/{own}{suffix.format(start=_term_start(own))}", headers=bearer(caller)
        )
        assert mine.status_code == 200
        denied = secured.get(
            f"/policies/{other}{suffix.format(start=_term_start(other))}", headers=bearer(caller)
        )
        assert denied.status_code == 403
        assert denied.headers["content-type"].startswith("application/problem+json")
        assert denied.json()["status"] == 403


def test_portability_credit_is_guarded(secured: TestClient, callers: list[dict[str, Any]]) -> None:
    paths = secured.get("/openapi.json").json()["paths"]
    if "/policies/{policy_id}/portability-credit" not in paths:
        pytest.skip("the portability extension (Section 4) is not in this tree")
    customer = _first(callers, "customer")
    other = _foreign(customer, callers)
    response = secured.get(f"/policies/{other}/portability-credit", headers=bearer(customer))
    assert response.status_code == 403


def test_no_token_on_a_policy_route_is_401(secured: TestClient) -> None:
    response = secured.get("/policies/P-2101/anything")
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")


def test_a_child_route_added_without_the_dependency_is_still_guarded(
    make_client: Callable[[Sequence[str] | None], TestClient], callers: list[dict[str, Any]]
) -> None:
    client = make_client([SECURITY])

    @client.app.get("/policies/{policy_id}/unguarded-extra")  # type: ignore[attr-defined]
    def extra(policy_id: str) -> dict[str, str]:
        return {"policy_id": policy_id, "secret": "would leak"}

    customer = _first(callers, "customer")
    own = customer["entitled_policy_ids"][0]
    other = _foreign(customer, callers)
    mine = client.get(f"/policies/{own}/unguarded-extra", headers=bearer(customer))
    assert mine.status_code == 200
    assert (
        client.get(f"/policies/{other}/unguarded-extra", headers=bearer(customer)).status_code
        == 403
    )


def test_without_the_security_wiring_a_customer_reads_another_policy(
    make_client: Callable[[Sequence[str] | None], TestClient], callers: list[dict[str, Any]]
) -> None:
    """The starting state Section 5 fixes: core with no guard registered."""
    client = make_client([PORTABILITY])
    customer = _first(callers, "customer")
    other = _foreign(customer, callers)
    assert client.get(f"/policies/{other}", headers=bearer(customer)).status_code == 200


def test_mcp_tool_reports_the_403_for_a_policy_that_is_not_the_callers(
    secured: TestClient, callers: list[dict[str, Any]]
) -> None:
    """The guard's 403 reaches an agent as a tool error through the MCP server (Section 2)."""
    import asyncio

    import httpx
    from mcp.shared.memory import create_connected_server_and_client_session
    from mcp.types import TextContent

    from policy_advisor import mcp_server

    customer = _first(callers, "customer")
    other = _foreign(customer, callers)
    transport = httpx.ASGITransport(app=secured.app)
    mcp_server.use_api(
        mcp_server.ApiClient("http://api.test", customer["token"], transport=transport)
    )

    async def call() -> Any:
        async with create_connected_server_and_client_session(mcp_server.mcp) as session:
            return await session.call_tool(
                "get_clauses_in_force", {"policy_id": other, "as_of": _term_start(other)}
            )

    try:
        result = asyncio.run(call())
    finally:
        mcp_server.use_api(None)
    text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
    assert result.isError
    assert "HTTP 403" in text
    assert f"not entitled to policy {other}" in text
