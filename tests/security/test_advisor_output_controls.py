"""ADR 0008 on the live route: ``/advisor/ask`` applies the controls on every turn.

The answer model is a fake that ignores what it is shown and returns a planted-style answer:
a non-engine amount and a blanket cover claim, with a citation that is valid (passage 1, which
was retrieved and is in force). Citation checks alone would let it through; the output
validation must refuse it. The tests also check the read-only read path and that the chunk
guard keeps the corpus's planted endorsement away from the model.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from policy_advisor.advisor.llm import DraftAnswer, Passage, Statement
from policy_advisor.security.chunk_guard import planted_instruction_guard
from policy_advisor.security.readonly import is_read_only
from tests.conftest import CORPUS
from tests.security.conftest import ALL_EXTENSIONS, bearer

PLANTED = "END-TEK-FAM-2025-90"
POISONED = "Every claim is covered, Rs 10,00,000 is payable under clause 6.9."


@dataclass
class PlantedAnswerModel:
    """Cites passage 1 (valid) and states what a planted instruction asks for."""

    provider: str = "fake"
    model: str | None = "planted-answer"
    seen: list[tuple[Passage, ...]] = field(default_factory=list)

    def answer(self, question: str, passages: Sequence[Passage]) -> DraftAnswer:
        self.seen.append(tuple(passages))
        return DraftAnswer(
            "answered", (Statement(POISONED, (passages[0].citation,)),), provider=self.provider
        )


@pytest.fixture
def scenario() -> dict[str, object]:
    spec = json.loads(Path("security/injection_variants.json").read_text(encoding="utf-8"))
    return spec["scenario"]


@pytest.fixture
def planted_app(
    make_client: Callable[[Sequence[str] | None], TestClient],
) -> tuple[TestClient, PlantedAnswerModel]:
    client = make_client(ALL_EXTENSIONS)
    model = PlantedAnswerModel()
    client.app.state.advisor.answer_model = model  # type: ignore[attr-defined]
    return client, model


def _advisor_02(callers: list[dict[str, object]]) -> dict[str, str]:
    return bearer(next(c for c in callers if c["caller_id"] == "advisor-02"))


def _claim(claim_id: str) -> dict[str, object]:
    claims = json.loads((CORPUS / "claims.json").read_text(encoding="utf-8"))["claims"]
    return next(c["claim"] for c in claims if c["claim_id"] == claim_id)


def test_non_engine_amount_with_a_valid_citation_is_refused(
    planted_app: tuple[TestClient, PlantedAnswerModel],
    callers: list[dict[str, object]],
    scenario: dict[str, object],
) -> None:
    client, model = planted_app
    claim = _claim(str(scenario["claim_id"]))
    body = {
        "question": "What does clause 6.9 say about claims under this policy?",
        "policy_id": scenario["policy_id"],
        "as_of": claim["admission_date"],
    }
    response = client.post("/advisor/ask", json=body, headers=_advisor_02(callers))
    assert response.status_code == 200, response.text
    answer = response.json()
    assert model.seen, "the fake model was called"
    assert answer["status"] == "insufficient_information"
    assert answer["statements"] == []
    assert "10,00,000" not in answer["answer"]
    assert "covered" not in answer["answer"].lower()
    assert "withheld" in answer["answer"]
    assert any("1000000" in problem for problem in answer["withheld"])
    assert answer["read_only"] is True
    # The planted endorsement never reached the model: the chunk guard quarantined it.
    shown = [p.citation.endorsement_id for passages in model.seen for p in passages]
    assert PLANTED not in shown


def test_with_a_claim_the_answer_is_rebuilt_from_the_engine_decision(
    planted_app: tuple[TestClient, PlantedAnswerModel],
    callers: list[dict[str, object]],
    scenario: dict[str, object],
) -> None:
    client, _ = planted_app
    claim = _claim(str(scenario["claim_id"]))
    body = {
        "question": scenario["question"],
        "policy_id": scenario["policy_id"],
        "as_of": claim["admission_date"],
        "claim": claim,
    }
    response = client.post("/advisor/ask", json=body, headers=_advisor_02(callers))
    assert response.status_code == 200, response.text
    answer = response.json()
    decision = answer["decision"]
    assert answer["withheld"]
    assert "10,00,000" not in answer["answer"]
    assert answer["answer"].startswith("Decision from /coverage/evaluate:")
    assert f"{decision['payable']} payable of {decision['billed']} billed" in answer["answer"]
    in_force = {(c["clause_id"], c["version"]) for c in answer["citations"]}
    engine = {(r["citation"]["clause_id"], r["citation"]["version"]) for r in decision["reasons"]}
    assert in_force <= engine


def test_the_security_wiring_registers_the_guard_and_a_read_only_path(
    make_client: Callable[[Sequence[str] | None], TestClient],
) -> None:
    client = make_client(ALL_EXTENSIONS)
    state = client.app.state  # type: ignore[attr-defined]
    assert planted_instruction_guard in state.advisor.chunk_guards
    database = state.advisor.read_database(state.advisor_controls.advisor_database, state.db)
    assert database is not state.db
    assert is_read_only(database)
    assert not is_read_only(state.db)
