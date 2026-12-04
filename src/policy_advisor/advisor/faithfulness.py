"""Faithfulness: is each statement of an answer supported by the clauses it cites?

Two checks, reported separately and never mixed:

- ``offline_support``: deterministic and key-free. A statement is supported when every content
  word in it appears in the text of the clauses it cites. It catches an answer that cites the
  wrong clause or adds facts the clause does not state; it cannot judge paraphrase, so a live
  model's answers score lower on it than on the judge. The offline extractive answerer copies
  clause sentences, so on its answers this check confirms the citation wiring, not language
  understanding.
- ``judge_support``: a live model reads each statement with its cited clauses and says whether
  the clauses support it. This is the demo's faithfulness judge (decision 9): the model
  ``PA_LLM_PROVIDER`` resolves to (``live_text_model``). Without a key it returns ``None``, so
  a missing key never reads as a score. Each judge call's latency and tokens are kept in
  ``FaithfulnessResult.calls``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from policy_advisor.advisor.llm import DraftAnswer, ModelCall, Passage, Statement, TextModel
from policy_advisor.advisor.prompts import JUDGE_SYSTEM_PROMPT
from policy_advisor.retrieval.corpus import ClauseKey, key_of
from policy_advisor.retrieval.lexical import STOPWORDS, TOKEN


@dataclass(frozen=True)
class StatementCheck:
    statement: str
    supported: bool
    unsupported_terms: tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class FaithfulnessResult:
    method: str
    checks: tuple[StatementCheck, ...]
    #: The live judge's calls (latency, tokens); empty for the offline check.
    calls: tuple[ModelCall, ...] = ()

    @property
    def score(self) -> float | None:
        """Share of statements supported; ``None`` when the answer made no statement."""
        if not self.checks:
            return None
        return sum(1 for c in self.checks if c.supported) / len(self.checks)


def _content(text: str) -> set[str]:
    return {t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS}


def _texts(statement: Statement, clause_text: Mapping[ClauseKey, str]) -> str:
    return "\n".join(clause_text.get(key_of(c), "") for c in statement.citations)


def offline_support(
    answer: DraftAnswer, clause_text: Mapping[ClauseKey, str]
) -> FaithfulnessResult:
    """``clause_text`` maps each citable clause to its wording text (title and body)."""
    checks = []
    for statement in answer.statements:
        source = _content(_texts(statement, clause_text))
        missing = tuple(sorted(_content(statement.text) - source))
        checks.append(
            StatementCheck(
                statement.text,
                bool(statement.citations) and not missing,
                missing,
                "no citation" if not statement.citations else "",
            )
        )
    return FaithfulnessResult("offline_support", tuple(checks))


def clause_text_of(passages: Sequence[Passage]) -> dict[ClauseKey, str]:
    return {key_of(p.citation): f"{p.title}\n{p.text}" for p in passages}


def judge_support(
    answer: DraftAnswer, clause_text: Mapping[ClauseKey, str], model: TextModel | None
) -> FaithfulnessResult | None:
    """The model judge. ``None`` without a live model, so a missing key never reads as a score."""
    if model is None:
        return None
    checks = []
    calls: list[ModelCall] = []
    traced = getattr(model, "call", None)
    for statement in answer.statements:
        user = f"Statement: {statement.text}\n\nCited clauses:\n{_texts(statement, clause_text)}"
        if traced is not None:
            completion = traced(JUDGE_SYSTEM_PROMPT, user, purpose="judge")
            raw = completion.text
            calls.append(completion.call)
        else:
            raw = model.complete(JUDGE_SYSTEM_PROMPT, user)
        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        try:
            verdict = json.loads(match.group(0)) if match else {}
        except json.JSONDecodeError:
            verdict = {}
        checks.append(
            StatementCheck(
                statement.text,
                verdict.get("supported") is True,
                reason=str(verdict.get("reason", "unreadable judge output")),
            )
        )
    return FaithfulnessResult(f"judge:{model.provider}:{model.model}", tuple(checks), tuple(calls))
