"""``GET /policies/{policy_id}/portability-credit`` (specs/portability.spec.md, AC-PRT-09, 10)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.api.auth import Caller
from policy_advisor.api.problems import Forbidden

ROUTE = "/policies/{}/portability-credit"
PROBLEMS = "https://acceler.example/problems/"


def get_credit(client: TestClient, policy_id: str, headers: dict[str, str], **params: str) -> Any:
    return client.get(ROUTE.format(policy_id), params=params, headers=headers)


@pytest.mark.spec("AC-PRT-01")
def test_corpus_policy_p2226_carries_credit_only_on_its_earlier_300000(
    credit_client: TestClient, advisor: dict[str, str]
) -> None:
    """P-2226: Alder Basic 500,000 from 1 August 2023, ported from 300,000 held since 2020."""
    response = get_credit(credit_client, "P-2226", advisor, as_of="2024-03-01")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["ported_sum_insured"], body["fresh_sum_insured"]) == (300_000, 200_000)
    credited = {w["code"]: w["credited_sum_insured"] for w in body["waiting_periods"]}
    assert credited == {"Excl03": 500_000, "Excl02": 300_000, "Excl01": 300_000}
    assert body["prior_cover"][0]["policy_ref"].startswith("PRIOR-")


@pytest.mark.spec("AC-PRT-09")
def test_as_of_is_required(credit_client: TestClient, advisor: dict[str, str]) -> None:
    response = get_credit(credit_client, "P-2226", advisor)
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEMS + "validation-error"


@pytest.mark.spec("AC-PRT-09")
def test_an_unknown_policy_is_not_found(credit_client: TestClient, advisor: dict[str, str]) -> None:
    response = get_credit(credit_client, "P-9999", advisor, as_of="2024-03-01")
    assert response.status_code == 404
    assert response.json()["type"] == PROBLEMS + "policy-not-found"


@pytest.mark.spec("AC-PRT-09")
def test_a_date_outside_cover_is_not_in_force(
    credit_client: TestClient, advisor: dict[str, str]
) -> None:
    response = get_credit(credit_client, "P-2226", advisor, as_of="2020-01-01")
    assert response.status_code == 422
    assert response.json()["type"] == PROBLEMS + "policy-not-in-force"


@pytest.mark.spec("AC-PRT-09")
def test_no_token_is_unauthorized(credit_client: TestClient) -> None:
    response = get_credit(credit_client, "P-2226", {}, as_of="2024-03-01")
    assert response.status_code == 401
    assert response.json()["type"] == PROBLEMS + "unauthorized"


@pytest.mark.spec("AC-PRT-10")
def test_the_route_runs_the_registered_policy_guards(
    credit_client: TestClient, customer: dict[str, str]
) -> None:
    seen: list[tuple[str, str]] = []

    def deny(caller: Caller, policy_id: str) -> None:
        seen.append((caller.caller_id, policy_id))
        raise Forbidden("test guard")

    credit_client.app.state.registry.policy_guards.append(deny)  # type: ignore[attr-defined]
    response = get_credit(credit_client, "P-2226", customer, as_of="2024-03-01")
    assert response.status_code == 403
    assert response.json()["type"] == PROBLEMS + "forbidden"
    assert seen == [("customer-C-0007", "P-2226")]
