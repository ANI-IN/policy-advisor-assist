"""``POST /advisor/ask`` and ``POST /advisor/search``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.advisor.llm import DraftAnswer, Passage, Statement
from policy_advisor.api.testing import auth_headers
from policy_advisor.domain.decision import Citation
from tests.retrieval import offline

P2207 = "For policy P-2207, admitted on 2024-06-13, what is the cataract limit?"
ADVISOR = auth_headers("advisor", 1)  # advisor-02 holds P-2201 to P-2300


def _ask(client: TestClient, **body: Any) -> dict[str, Any]:
    response = client.post("/advisor/ask", json=body, headers=ADVISOR)
    assert response.status_code == 200, response.text
    return response.json()


def test_policy_question_cites_the_version_in_force_for_its_term(app_client: TestClient) -> None:
    body = _ask(app_client, question=P2207, policy_id="P-2207", as_of="2024-06-13")
    assert body["status"] == "answered"
    assert body["scope"]["version"] == "v2"
    assert body["scope"]["governed_from"] == "2024-03-15"
    assert body["citations"]
    for citation in body["citations"]:
        assert citation["wording_id"] == "ALD-BAS@v2"
        assert citation["version"] == "v2"
    assert {
        "clause_id": "ALD-BAS-5.4",
        "version": "v2",
        "wording_id": "ALD-BAS@v2",
        "endorsement_id": None,
    } in body["citations"]
    for statement in body["statements"]:
        assert statement["citations"]
    assert body["provider"] == "offline"


def test_every_citation_was_retrieved(app_client: TestClient) -> None:
    for question in offline.questions("gold")[:12]:
        body = _ask(
            app_client,
            question=question["question"],
            plan_code=question["plan_code"],
            as_of=question["as_of"],
        )
        retrieved = {
            (c["clause_id"], c["wording_id"], c["endorsement_id"])
            for r in body["retrieved"]
            for c in r["citations"]
        }
        for citation in body["citations"]:
            assert (citation["clause_id"], citation["wording_id"], citation["endorsement_id"]) in (
                retrieved
            )


class _CitesWrongVersion:
    """An answer model that cites the latest version whatever was retrieved."""

    provider = "test"
    model = None

    def answer(self, question: str, passages: Sequence[Passage]) -> DraftAnswer:
        latest = Citation(clause_id="ALD-BAS-5.4", version="v3", wording_id="ALD-BAS@v3")
        return DraftAnswer("answered", (Statement("The cataract limit is the v3 one.", (latest,)),))


class PermissionDeniedError(Exception):
    """Stands in for the provider SDK's error: same module root and ``status_code``."""

    __module__ = "openai._exceptions"
    status_code = 403


class _ProviderRefuses:
    provider = "openai"
    model = "no-access-model"

    def answer(self, question: str, passages: Sequence[Passage]) -> DraftAnswer:
        raise PermissionDeniedError("Error code: 403")


def test_a_provider_error_is_a_502_problem_that_names_the_model(app_client: TestClient) -> None:
    state = app_client.app.state.advisor  # type: ignore[attr-defined]
    previous = state.answer_model
    state.answer_model = _ProviderRefuses()
    try:
        response = app_client.post(
            "/advisor/ask",
            json={"question": P2207, "policy_id": "P-2207", "as_of": "2024-06-13"},
            headers=ADVISOR,
        )
    finally:
        state.answer_model = previous
    assert response.status_code == 502
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"].endswith("/model-provider-error")
    assert body["provider_status"] == 403
    assert "openai:no-access-model" in body["detail"]


def test_citations_not_in_force_are_dropped_and_the_answer_is_insufficient(
    app_client: TestClient,
) -> None:
    state = app_client.app.state.advisor  # type: ignore[attr-defined]
    previous = state.answer_model
    state.answer_model = _CitesWrongVersion()
    try:
        body = _ask(app_client, question=P2207, policy_id="P-2207", as_of="2024-06-13")
    finally:
        state.answer_model = previous
    assert body["status"] == "insufficient_information"
    assert body["citations"] == []
    assert body["statements"] == []
    assert body["dropped_citations"] == [
        {
            "citation": {
                "clause_id": "ALD-BAS-5.4",
                "version": "v3",
                "wording_id": "ALD-BAS@v3",
                "endorsement_id": None,
            },
            "reason": "not_retrieved",
        }
    ]


def test_output_checks_run_before_citation_checks(app_client: TestClient) -> None:
    state = app_client.app.state.advisor  # type: ignore[attr-defined]
    state.output_checks.append(lambda q, draft, passages: DraftAnswer("insufficient_information"))
    try:
        body = _ask(app_client, question=P2207, policy_id="P-2207", as_of="2024-06-13")
    finally:
        state.output_checks.clear()
    assert body["status"] == "insufficient_information"
    assert body["answer"] == "The retrieved clauses do not answer this question."


def test_a_money_question_points_to_the_rules_engine(app_client: TestClient) -> None:
    question = next(q for q in offline.questions("gold") if q["question"].startswith("How much"))
    body = _ask(
        app_client,
        question=question["question"],
        plan_code=question["plan_code"],
        as_of=question["as_of"],
    )
    assert body["note"] is not None
    assert "/coverage/evaluate" in body["note"]
    assert body["decision"] is None


def test_a_claim_gets_the_rules_engine_decision(app_client: TestClient) -> None:
    from datetime import date

    from tests.factories import claim_body

    claim = claim_body("P-2207", date(2024, 6, 13))
    body = _ask(app_client, question=P2207, policy_id="P-2207", as_of="2024-06-13", claim=claim)
    assert body["decision"]["policy_id"] == "P-2207"
    assert body["decision"]["wording_id"] == "ALD-BAS@v2"
    assert isinstance(body["decision"]["payable"], int)
    assert body["decision"]["decision_id"]
    assert body["note"] is None


def test_search_returns_ranked_clauses_with_text(app_client: TestClient) -> None:
    question = offline.questions("gold")[0]
    response = app_client.post(
        "/advisor/search",
        json={"query": question["question"], "plan_code": "ALD-BAS", "as_of": "2026-11-30", "k": 3},
        headers=ADVISOR,
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert [r["rank"] for r in results] == [1, 2, 3]
    assert results[0]["clause_id"] == "ALD-BAS-3.2"
    assert results[0]["text"]
    assert all(r["wording_id"] == "ALD-BAS@v3" for r in results)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"question": P2207, "as_of": "2024-06-13"}, 422),
        (
            {
                "question": P2207,
                "as_of": "2024-06-13",
                "policy_id": "P-2207",
                "plan_code": "ALD-BAS",
            },
            422,
        ),
        ({"question": P2207, "policy_id": "P-2207"}, 422),
        ({"question": P2207, "as_of": "2024-06-13", "plan_code": "NOPE"}, 404),
        ({"question": P2207, "as_of": "2024-06-13", "policy_id": "P-9999"}, 404),
    ],
)
def test_bad_requests_are_problems(
    app_client: TestClient, body: dict[str, Any], status: int
) -> None:
    response = app_client.post("/advisor/ask", json=body, headers=ADVISOR)
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")


def test_a_token_is_required(app_client: TestClient) -> None:
    response = app_client.post(
        "/advisor/ask", json={"question": P2207, "policy_id": "P-2207", "as_of": "2024-06-13"}
    )
    assert response.status_code == 401


def test_policy_guards_run_on_the_policy(app_client: TestClient) -> None:
    from policy_advisor.api.problems import Forbidden

    registry = app_client.app.state.registry  # type: ignore[attr-defined]

    def deny(caller: Any, policy_id: str) -> None:
        raise Forbidden("denied in test")

    registry.policy_guards.append(deny)
    try:
        response = app_client.post(
            "/advisor/ask",
            json={"question": P2207, "policy_id": "P-2207", "as_of": "2024-06-13"},
            headers=ADVISOR,
        )
    finally:
        registry.policy_guards.remove(deny)
    assert response.status_code == 403


def test_readiness_reports_the_vector_store(app_client: TestClient) -> None:
    body = app_client.get("/readyz").json()
    assert body["checks"]["vector_store"] is True


def test_openapi_adds_the_advisor_paths(app_client: TestClient) -> None:
    paths = app_client.get("/openapi.json").json()["paths"]
    assert "/advisor/ask" in paths
    assert "/advisor/search" in paths


def test_nothing_was_computed_live(app_client: TestClient) -> None:
    """Every request above ran on the committed caches: no model was loaded."""
    retriever = app_client.app.state.advisor._retriever  # type: ignore[attr-defined]
    assert retriever.embedder.computed == 0
    assert retriever.reranker.computed == 0
