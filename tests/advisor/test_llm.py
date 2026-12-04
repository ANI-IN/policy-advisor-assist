"""Answer models: the offline answerer and reading a live model's JSON."""

from __future__ import annotations

import pytest

from policy_advisor.advisor.llm import (
    AnthropicModel,
    OfflineAnswerer,
    OpenAIModel,
    Passage,
    get_answer_model,
    parse_answer,
)
from policy_advisor.domain.decision import Citation

C1 = Citation(clause_id="ALD-BAS-5.4", version="v2", wording_id="ALD-BAS@v2")
C2 = Citation(clause_id="ALD-BAS-3.2", version="v2", wording_id="ALD-BAS@v2")
PASSAGES = [
    Passage(1, C1, "Cataract", "Cataract treatment is payable up to Rs 40,000 per eye.", 1),
    Passage(
        2, C2, "Specific waiting periods", "Cataract is excluded for 24 months. Hernia too.", 2
    ),
]


class _Fake:
    provider = "fake"
    model = "fake-1"


def test_offline_answer_is_extractive_and_cites_each_sentence() -> None:
    draft = OfflineAnswerer().answer("What is the cataract limit?", PASSAGES)
    assert draft.status == "answered"
    assert draft.statements[0].citations == (C1,)
    for statement in draft.statements:
        assert any(statement.text in p.text for p in PASSAGES)
    assert "[ALD-BAS-5.4 v2]" in draft.text


def test_offline_answer_is_deterministic() -> None:
    first = OfflineAnswerer().answer("cataract waiting period", PASSAGES)
    assert first == OfflineAnswerer().answer("cataract waiting period", PASSAGES)


def test_no_matching_words_is_insufficient() -> None:
    draft = OfflineAnswerer().answer("dental implants abroad", PASSAGES)
    assert draft.status == "insufficient_information"
    assert draft.citations == ()


def test_parse_answer_drops_invented_passage_numbers() -> None:
    raw = '{"status": "answered", "statements": [{"text": "Limit is 40,000.", "cites": [1, 7]}]}'
    draft = parse_answer(raw, PASSAGES, _Fake())
    assert draft.statements[0].citations == (C1,)
    assert draft.provider == "fake"


def test_parse_answer_reads_insufficient_and_garbage() -> None:
    assert parse_answer('{"status": "insufficient_information"}', PASSAGES, _Fake()).status == (
        "insufficient_information"
    )
    assert parse_answer("not json", PASSAGES, _Fake()).status == "insufficient_information"


def test_offline_is_the_default_and_live_models_need_their_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert isinstance(get_answer_model("offline"), OfflineAnswerer)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        OpenAIModel()
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        AnthropicModel()
