"""The live provider layer with fake SDK clients: no network, no real key.

Covers provider resolution (``PA_LLM_PROVIDER=auto``), the model override, the request each
provider sends, the usage and latency each call records, the judge's call records, and the
SKIP paths of ``make live-check``, ``make live-smoke`` and ``make injection-live``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from policy_advisor import settings as settings_module
from policy_advisor.advisor import live
from policy_advisor.advisor.faithfulness import clause_text_of, judge_support
from policy_advisor.advisor.llm import (
    DEFAULT_MODELS,
    AnthropicModel,
    DraftAnswer,
    OpenAIModel,
    Passage,
    Statement,
    get_answer_model,
    live_text_model,
)
from policy_advisor.domain.decision import Citation
from policy_advisor.settings import OFFLINE_WARNING, Settings

FAKE_KEY = "fake-key-for-tests-only-0000"
C1 = Citation(clause_id="ALD-BAS-3.2", version="v3", wording_id="ALD-BAS@v3")
PASSAGES = (Passage(1, C1, "Waiting periods", "Cataract has a waiting period of 24 months.", 1),)


@pytest.fixture(autouse=True)
def no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "PA_LLM_PROVIDER", "PA_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings_module, "_warned_offline", False)


def make_settings(**env: str) -> Settings:
    return Settings(_env_file=None, **env)  # pyright: ignore[reportCallIssue]


# Resolution ------------------------------------------------------------------------------------


def test_auto_prefers_anthropic_then_openai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    assert make_settings().resolved_llm_provider() == "openai"
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    assert make_settings().resolved_llm_provider() == "anthropic"
    monkeypatch.setenv("PA_LLM_PROVIDER", "openai")
    assert make_settings().resolved_llm_provider() == "openai"


def test_auto_without_a_key_is_offline_with_one_warning(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert make_settings().resolved_llm_provider() == "offline"
    assert make_settings().resolved_llm_provider() == "offline"
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.count(OFFLINE_WARNING) == 1
    assert isinstance(get_answer_model("offline").provider, str)
    assert live_text_model(settings=make_settings()) is None


def test_a_blank_key_counts_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    assert make_settings().configured_providers() == []


def test_keys_never_appear_in_the_settings_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    settings = make_settings()
    assert FAKE_KEY not in repr(settings)
    assert FAKE_KEY not in str(settings.model_dump())
    assert settings.api_key("openai") == FAKE_KEY


def test_model_override_applies_to_the_chosen_provider_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("PA_LLM_MODEL", "claude-test-model")
    settings = make_settings()
    assert AnthropicModel(settings=settings, client=object()).model == "claude-test-model"
    assert OpenAIModel(settings=settings, client=object()).model == DEFAULT_MODELS["openai"]
    assert OpenAIModel("gpt-explicit", settings=settings, client=object()).model == "gpt-explicit"


def test_a_live_provider_without_its_key_refuses_to_start() -> None:
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        AnthropicModel(settings=make_settings())
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        OpenAIModel(settings=make_settings())


# Fake SDK clients ------------------------------------------------------------------------------


class RejectedTemperature(Exception):
    status_code = 400

    def __init__(self) -> None:
        super().__init__("Unsupported value: 'temperature' does not support 0 with this model.")


@dataclass
class FakeOpenAI:
    reply: str
    reject_temperature: bool = False
    requests: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        if self.reject_temperature and "temperature" in kwargs:
            raise RejectedTemperature
        message = SimpleNamespace(content=self.reply)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=SimpleNamespace(prompt_tokens=120, completion_tokens=30),
        )


@dataclass
class FakeAnthropic:
    reply: str
    stop_reason: str = "end_turn"
    requests: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=self.reply)],
            usage=SimpleNamespace(input_tokens=200, output_tokens=40),
        )


ANSWER = '{"status": "answered", "statements": [{"text": "24 months.", "cites": [1]}]}'


def test_openai_sends_temperature_zero_json_and_records_usage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeOpenAI(ANSWER)
    model = OpenAIModel("gpt-test", settings=make_settings(), client=client)
    with caplog.at_level(logging.INFO, logger="policy_advisor.llm"):
        draft = model.answer("cataract waiting period?", PASSAGES)
    request = client.requests[0]
    assert request["temperature"] == 0
    assert request["response_format"] == {"type": "json_object"}
    assert request["model"] == "gpt-test"
    assert draft.status == "answered"
    assert draft.statements[0].citations == (C1,)
    assert draft.usage is not None
    assert (draft.usage.provider, draft.usage.model, draft.usage.purpose) == (
        "openai",
        "gpt-test",
        "answer",
    )
    assert (draft.usage.input_tokens, draft.usage.output_tokens) == (120, 30)
    assert draft.usage.latency_ms >= 0
    logged = [r for r in caplog.records if r.getMessage() == "model call"]
    assert logged
    assert logged[0].model_call["output_tokens"] == 30  # type: ignore[attr-defined]


def test_openai_drops_temperature_once_the_model_rejects_it() -> None:
    client = FakeOpenAI(ANSWER, reject_temperature=True)
    model = OpenAIModel("gpt-test", settings=make_settings(), client=client)
    assert model.complete("system", "user") == ANSWER
    assert model.complete("system", "user") == ANSWER
    assert ["temperature" in r for r in client.requests] == [True, False, False]


def test_anthropic_uses_default_sampling_and_low_effort() -> None:
    client = FakeAnthropic(ANSWER)
    model = AnthropicModel(settings=make_settings(), client=client)
    draft = model.answer("cataract waiting period?", PASSAGES)
    request = client.requests[0]
    assert request["model"] == DEFAULT_MODELS["anthropic"] == "claude-sonnet-5-5"
    assert "temperature" not in request
    assert request["output_config"] == {"effort": "low"}
    assert draft.usage is not None
    assert (draft.usage.input_tokens, draft.usage.output_tokens) == (200, 40)


def test_anthropic_refusal_reads_as_insufficient_information() -> None:
    client = FakeAnthropic("", stop_reason="refusal")
    model = AnthropicModel(settings=make_settings(), client=client)
    assert model.answer("question", PASSAGES).status == "insufficient_information"


def test_the_judge_records_each_live_call() -> None:
    client = FakeOpenAI('{"supported": true, "reason": "stated in the clause"}')
    judge = OpenAIModel("gpt-judge", settings=make_settings(), client=client)
    draft = DraftAnswer("answered", (Statement("Cataract waits 24 months.", (C1,)),))
    result = judge_support(draft, clause_text_of(PASSAGES), judge)
    assert result is not None
    assert result.score == 1.0
    assert [c.purpose for c in result.calls] == ["judge"]
    assert "Cataract has a waiting period" in client.requests[0]["messages"][1]["content"]


# make live-check, live-smoke, injection-live ---------------------------------------------------


def test_live_check_without_keys_skips_with_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert live.check(make_settings()) == 2
    assert "SKIP" in capsys.readouterr().out


def test_live_check_reports_pass_and_fail(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)

    class Broken:
        model = "gpt-broken"

        def call(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError(f"401 invalid key {FAKE_KEY}")

    def build(provider: str, model: str | None = None, settings: Settings | None = None) -> Any:
        if provider == "anthropic":
            return AnthropicModel(settings=settings, client=FakeAnthropic('{"ok": true}'))
        return Broken()

    monkeypatch.setattr(live, "build_live_model", build)
    assert live.check(make_settings()) == 1
    out = capsys.readouterr().out
    assert "PASS   anthropic  claude-sonnet-5-5" in out
    assert "FAIL   openai     gpt-broken" in out
    assert FAKE_KEY not in out


def test_live_smoke_without_keys_skips_with_exit_0(capsys: pytest.CaptureFixture[str]) -> None:
    assert live.smoke(make_settings(), None, 3, None, skip_injection=False) == 0
    assert "SKIP" in capsys.readouterr().out


def test_injection_live_without_keys_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    live_injection = pytest.importorskip(
        "policy_advisor.security.live_injection", reason="Section 5 adds the security package"
    )
    assert live_injection.main([]) == 2
    assert "SKIP" in capsys.readouterr().out
