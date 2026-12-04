"""Input controls on ``/advisor/ask``: ``app.state.advisor_controls.before_model`` runs before
the model call, and the model receives only what it returns. The controls here are a fake, so
the test does not depend on the security block."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.advisor.llm import DraftAnswer, OfflineAnswerer, Passage
from policy_advisor.advisor.service import ModelInput, prepare_model_input
from policy_advisor.api.testing import auth_headers

P2207 = "For policy P-2207, admitted on 2024-06-13, what is the cataract limit?"
ADVISOR = auth_headers("advisor", 1)  # advisor-02 holds P-2201 to P-2300
MARK = "[seen by before_model]"


@dataclass
class FakeControls:
    """Marks the question and every passage, and records each request it was given."""

    seen: list[Any] = field(default_factory=list)

    def before_model(self, request: Any) -> Any:
        self.seen.append(request)
        return replace(
            request,
            question=f"{MARK} {request.question}",
            context=tuple(replace(c, text=f"{MARK} {c.text}") for c in request.context),
            claim_notes=None,
            tool_results=(),
        )


@dataclass
class RecordingModel:
    """The offline answerer, keeping what it was given."""

    provider: str = "offline"
    model: str | None = None
    received: list[tuple[str, tuple[Passage, ...]]] = field(default_factory=list)

    def answer(self, question: str, passages: Sequence[Passage]) -> DraftAnswer:
        self.received.append((question, tuple(passages)))
        return OfflineAnswerer().answer(question, passages)


@pytest.fixture
def controlled(app_client: TestClient) -> Iterator[tuple[FakeControls, RecordingModel]]:
    state = app_client.app.state  # type: ignore[attr-defined]
    controls, recorder = FakeControls(), RecordingModel()
    previous_model = state.advisor.answer_model
    state.advisor_controls = controls
    state.advisor.answer_model = recorder
    try:
        yield controls, recorder
    finally:
        del state.advisor_controls
        state.advisor.answer_model = previous_model


def test_the_model_receives_only_what_before_model_returns(
    app_client: TestClient, controlled: tuple[FakeControls, RecordingModel]
) -> None:
    controls, recorder = controlled
    response = app_client.post(
        "/advisor/ask",
        json={"question": P2207, "policy_id": "P-2207", "as_of": "2024-06-13"},
        headers=ADVISOR,
    )
    assert response.status_code == 200, response.text

    assert len(controls.seen) == 1
    request = controls.seen[0]
    assert request.question == P2207
    assert request.context
    assert not any(MARK in c.text for c in request.context)
    assert request.claim_notes is None
    assert request.tool_results == ()

    assert len(recorder.received) == 1
    question, passages = recorder.received[0]
    assert question == f"{MARK} {P2207}"
    assert passages
    assert all(p.text.startswith(MARK) for p in passages)
    assert [p.citation for p in passages] == [c.citation for c in request.context]


def test_without_controls_nothing_is_called() -> None:
    passage = Passage(1, None, "Cataract", "Cataract is paid up to the limit.", 1)  # type: ignore[arg-type]
    prepared = prepare_model_input(None, "What is the cataract limit?", [passage])
    assert prepared == ModelInput(prepared.system_prompt, "What is the cataract limit?", (passage,))
    assert prepare_model_input(object(), "q", [passage]).question == "q"
