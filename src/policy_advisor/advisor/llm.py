"""Answer models behind the advisor (CONTRACT.md section 4, decision 9).

Every provider takes the question and the retrieved passages and returns statements, each
citing the passages it rests on. The advisor checks those citations afterwards; a provider
never decides what counts as a valid citation, and never computes an amount.

- ``anthropic`` and ``openai``: the live models, and the demo path. ``PA_LLM_PROVIDER=auto``
  picks Anthropic when ``ANTHROPIC_API_KEY`` is set, otherwise OpenAI when ``OPENAI_API_KEY``
  is set. ``PA_LLM_MODEL`` overrides the model; the defaults are in ``DEFAULT_MODELS``.
- ``offline``: a deterministic extractive answerer, the CI and no-key fallback. It copies the
  sentences that best match the question, each cited to the clause it came from.

Every live call records its latency and token usage (``ModelCall``): on the draft answer, in
the ``/advisor/ask`` response and in a ``model call`` log line. Keys are never logged.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal, Protocol

from policy_advisor.advisor.prompts import ANSWER_SYSTEM_PROMPT, render_passages
from policy_advisor.domain.decision import Citation
from policy_advisor.retrieval.lexical import STOPWORDS, TOKEN
from policy_advisor.settings import KEY_VARIABLES, LiveProvider, Settings

Status = Literal["answered", "insufficient_information"]

#: Default model per live provider; ``PA_LLM_MODEL`` overrides it.
#: - anthropic: Claude Sonnet 5.5, from the current-models table of Anthropic's API reference,
#:   checked 4 December 2026.
#: - openai: GPT-6.2 Astra. platform.openai.com/docs/models (now developers.openai.com/api/docs/
#:   models) says "If you're not sure where to start, use GPT-6.2 Astra"; checked 4 December
#:   2026. It lists Chat Completions among the model's endpoints.
DEFAULT_MODELS: dict[LiveProvider, str] = {
    "anthropic": "claude-sonnet-5-5",
    "openai": "gpt-6.2-astra",
}


@dataclass(frozen=True)
class Passage:
    """One clause as the answer model sees it: numbered from 1 in retrieval order."""

    number: int
    citation: Citation
    title: str
    text: str
    rank: int


@dataclass(frozen=True)
class Statement:
    text: str
    citations: tuple[Citation, ...]


@dataclass(frozen=True)
class DraftAnswer:
    status: Status
    statements: tuple[Statement, ...] = ()
    provider: str = "offline"
    model: str | None = None
    raw: str | None = field(default=None, repr=False)
    #: The live call that produced this draft; ``None`` for the offline answerer.
    usage: ModelCall | None = None

    @property
    def text(self) -> str:
        if self.status != "answered":
            return "The retrieved clauses do not answer this question."
        return " ".join(
            f"{s.text} [{', '.join(_label(c) for c in s.citations)}]" for s in self.statements
        )

    @property
    def citations(self) -> tuple[Citation, ...]:
        seen: dict[tuple[str, str, str | None], Citation] = {}
        for statement in self.statements:
            for citation in statement.citations:
                seen.setdefault(
                    (citation.clause_id, citation.wording_id, citation.endorsement_id), citation
                )
        return tuple(seen.values())


def _label(citation: Citation) -> str:
    label = f"{citation.clause_id} {citation.version}"
    if citation.endorsement_id:
        label += f" {citation.endorsement_id}"
    return label


class Named(Protocol):
    """Which provider and model produced an answer; read-only for the protocols below."""

    @property
    def provider(self) -> str: ...

    @property
    def model(self) -> str | None: ...


class AnswerModel(Named, Protocol):
    def answer(self, question: str, passages: Sequence[Passage]) -> DraftAnswer: ...


class TextModel(Named, Protocol):
    """A live model that takes a system prompt and a user message and returns text."""

    def complete(self, system: str, user: str) -> str: ...


# Offline ---------------------------------------------------------------------------------------

#: Words that say which plan or policy a question is about, not what it asks.
_SCOPE_WORDS = frozenset(
    [
        "alder",
        "teak",
        "basic",
        "plus",
        "family",
        "floater",
        "synthetic",
        "policy",
        "plan",
        "admitted",
        "covered",
        "cover",
        "insurer",
        "wording",
    ]
)
_SENTENCE = re.compile(r"(?<=\.)\s+(?=[A-Z])")


def _terms(text: str) -> set[str]:
    terms = set()
    for token in TOKEN.findall(text.lower()):
        if token in STOPWORDS or token in _SCOPE_WORDS or token.isdigit():
            continue
        terms.add(token[:-1] if len(token) > 4 and token.endswith("s") else token)
    return terms


class OfflineAnswerer:
    """Deterministic extractive answers: the best-matching sentences, each with its clause.

    A sentence's match is the number of the question's content words found in the sentence
    or its clause title. The best sentence must match at least ``min_overlap`` words,
    otherwise the answer is "insufficient information". Up to ``max_statements`` sentences
    are taken, at most one per clause, each sharing at least half as many words as the best.
    """

    provider = "offline"
    model = None

    def __init__(self, min_overlap: int = 1, max_statements: int = 3) -> None:
        self.min_overlap = min_overlap
        self.max_statements = max_statements

    def answer(self, question: str, passages: Sequence[Passage]) -> DraftAnswer:
        wanted = _terms(question)
        scored: list[tuple[int, int, int, str, Passage]] = []
        for passage in passages:
            title = _terms(passage.title)
            for index, sentence in enumerate(_SENTENCE.split(passage.text)):
                overlap = len(wanted & (_terms(sentence) | title))
                if overlap:
                    scored.append((overlap, passage.rank, index, sentence.strip(), passage))
        scored.sort(key=lambda s: (-s[0], s[1], s[2]))
        if not scored or scored[0][0] < self.min_overlap:
            return DraftAnswer("insufficient_information", provider=self.provider)
        best = scored[0][0]
        chosen: list[tuple[int, int, int, str, Passage]] = []
        used: set[tuple[str, str, str | None]] = set()
        for item in scored:
            citation = item[4].citation
            key = (citation.clause_id, citation.wording_id, citation.endorsement_id)
            if key in used or item[0] * 2 < best:
                continue
            chosen.append(item)
            used.add(key)
            if len(chosen) == self.max_statements:
                break
        chosen.sort(key=lambda s: (s[1], s[4].number, s[2]))
        return DraftAnswer(
            "answered",
            tuple(Statement(sentence, (p.citation,)) for _, _, _, sentence, p in chosen),
            provider=self.provider,
        )


# Live models -----------------------------------------------------------------------------------

logger = logging.getLogger("policy_advisor.llm")


@dataclass(frozen=True)
class ModelCall:
    """One request to a live provider, as it goes into the trace and the logs. No key, no text."""

    provider: str
    model: str
    purpose: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.model,
            "purpose": self.purpose,
            "latency_ms": self.latency_ms,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


@dataclass(frozen=True)
class Completion:
    text: str
    call: ModelCall


class LiveModel:
    """Shared by the provider classes: timing, usage, logging and the answer format.

    Retries with exponential backoff on 408, 409, 429, 5xx and connection errors are done by
    the provider SDK (``max_retries``); ``timeout`` is per request. ``client`` replaces the SDK
    client, which is how the tests run without a network.
    """

    provider: str = "live"
    model: str

    def call(self, system: str, user: str, *, purpose: str = "complete") -> Completion:
        started = time.perf_counter()
        text, input_tokens, output_tokens = self._request(system, user)
        call = ModelCall(
            provider=self.provider,
            model=self.model,
            purpose=purpose,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
        logger.info("model call", extra={"model_call": call.as_dict()})
        return Completion(text, call)

    def complete(self, system: str, user: str) -> str:
        return self.call(system, user).text

    def answer(self, question: str, passages: Sequence[Passage]) -> DraftAnswer:
        completion = self.call(*answer_messages(question, passages), purpose="answer")
        draft = parse_answer(completion.text, passages, self)
        return replace(draft, usage=completion.call)

    def _request(self, system: str, user: str) -> tuple[str, int | None, int | None]:
        raise NotImplementedError


def _model_name(provider: LiveProvider, model: str | None, settings: Settings) -> str:
    """``model``, else ``PA_LLM_MODEL`` when it was set for this provider, else the default.

    ``PA_LLM_MODEL`` belongs to the provider ``PA_LLM_PROVIDER`` names (or ``auto`` picks), so
    a Claude model id is never sent to OpenAI when both keys are set.
    """
    if model:
        return model
    chosen = settings.llm_provider
    if chosen == "auto":
        chosen = (settings.configured_providers() or ["offline"])[0]
    if settings.llm_model and chosen == provider:
        return settings.llm_model
    return DEFAULT_MODELS[provider]


def _key(provider: LiveProvider, api_key: str | None, settings: Settings | None) -> str:
    key = api_key or (settings or Settings()).api_key(provider)
    if not key:
        raise RuntimeError(f"the {provider} provider needs {KEY_VARIABLES[provider]}")
    return key


class OpenAIModel(LiveModel):
    """Chat Completions with a JSON object reply and temperature 0.

    Some OpenAI reasoning models accept only the default temperature. When the API rejects
    ``temperature`` the request is sent once more without it, and later requests leave it out.
    """

    provider = "openai"

    def __init__(
        self,
        model: str | None = None,
        *,
        settings: Settings | None = None,
        api_key: str | None = None,
        client: Any = None,
    ) -> None:
        settings = settings or Settings()
        self.model = _model_name("openai", model, settings)
        self.send_temperature = True
        if client is None:
            from openai import OpenAI

            client = OpenAI(
                api_key=_key("openai", api_key, settings),
                timeout=settings.llm_timeout_seconds,
                max_retries=settings.llm_max_retries,
            )
        self._client = client

    def _create(self, system: str, user: str) -> Any:
        options: dict[str, Any] = {"temperature": 0} if self.send_temperature else {}
        return self._client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
            **options,
        )

    def _request(self, system: str, user: str) -> tuple[str, int | None, int | None]:
        try:
            response = self._create(system, user)
        except Exception as error:
            if not (self.send_temperature and _rejects_temperature(error)):
                raise
            self.send_temperature = False
            response = self._create(system, user)
        usage = getattr(response, "usage", None)
        return (
            response.choices[0].message.content or "",
            getattr(usage, "prompt_tokens", None),
            getattr(usage, "completion_tokens", None),
        )


def _rejects_temperature(error: Exception) -> bool:
    return getattr(error, "status_code", None) == 400 and "temperature" in str(error).lower()


class AnthropicModel(LiveModel):
    """The Messages API. Sampling stays at the model's default: current Claude models reject a
    non-default temperature. Low effort keeps the answer short; the JSON format, the citation
    check and the output validation do the rest. A refusal reads as "insufficient information".
    The server-side fallback beta reruns a refused request on the provider's fallback model.
    """

    provider = "anthropic"

    def __init__(
        self,
        model: str | None = None,
        *,
        settings: Settings | None = None,
        api_key: str | None = None,
        client: Any = None,
    ) -> None:
        settings = settings or Settings()
        self.model = _model_name("anthropic", model, settings)
        if client is None:
            import anthropic

            client = anthropic.Anthropic(
                api_key=_key("anthropic", api_key, settings),
                timeout=settings.llm_timeout_seconds,
                max_retries=settings.llm_max_retries,
            )
        self._client = client

    def _request(self, system: str, user: str) -> tuple[str, int | None, int | None]:
        response = self._client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        usage = getattr(response, "usage", None)
        tokens = (getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None))
        if response.stop_reason == "refusal":
            return '{"status": "insufficient_information", "statements": []}', *tokens
        text = "".join(block.text for block in response.content if block.type == "text")
        return text, *tokens


def answer_messages(question: str, passages: Sequence[Passage]) -> tuple[str, str]:
    user = f"Question: {question}\n\nPassages:\n{render_passages(passages)}"
    return ANSWER_SYSTEM_PROMPT, user


def parse_answer(raw: str, passages: Sequence[Passage], model: Named) -> DraftAnswer:
    """Read the model's JSON. Passage numbers it invents are dropped, not trusted."""
    by_number = {p.number: p for p in passages}
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    try:
        data = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        data = {}
    statements = []
    for item in data.get("statements", []) if isinstance(data, dict) else []:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            continue
        cites = tuple(
            by_number[n].citation
            for n in item.get("cites", [])
            if isinstance(n, int) and n in by_number
        )
        statements.append(Statement(item["text"].strip(), cites))
    status: Status = (
        "answered"
        if statements and data.get("status") != "insufficient_information"
        else "insufficient_information"
    )
    return DraftAnswer(
        status,
        tuple(statements) if status == "answered" else (),
        provider=model.provider,
        model=model.model,
        raw=raw,
    )


def build_live_model(
    provider: LiveProvider, model: str | None = None, settings: Settings | None = None
) -> OpenAIModel | AnthropicModel:
    if provider == "openai":
        return OpenAIModel(model, settings=settings)
    return AnthropicModel(model, settings=settings)


def get_answer_model(
    provider: str, model: str | None = None, settings: Settings | None = None
) -> AnswerModel:
    """``provider`` is the resolved one: ``offline``, ``openai`` or ``anthropic``."""
    if provider in ("openai", "anthropic"):
        return build_live_model(provider, model, settings)  # type: ignore[arg-type]
    return OfflineAnswerer()


def live_text_model(model: str | None = None, settings: Settings | None = None) -> TextModel | None:
    """The live model for the faithfulness judge and the injection exercise: the provider
    ``PA_LLM_PROVIDER`` resolves to, or ``None`` when that is ``offline`` (no key set)."""
    settings = settings or Settings()
    provider = settings.resolved_llm_provider()
    if provider == "offline":
        return None
    return build_live_model(provider, model, settings)
