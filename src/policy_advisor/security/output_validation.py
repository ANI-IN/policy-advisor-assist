"""Output validation for the advisor (ADR 0008, with ADR 0002 as the money rule).

The model's reply is checked against facts the model cannot change:

* Citations. Every cited clause must be one that was retrieved for this question and that is
  in force for the policy on the date asked about. A clause the model invented, a clause from
  another plan, or a clause from a version that does not govern the term is a failure.
* Amounts. Every rupee figure in the answer must be one the rules engine produced for this
  claim (billed, payable, claim limit, or a reason's amount), or a figure quoted from a typed
  clause the engine itself reads (a room-rent cap, for example). The model never computes
  money (ADR 0002).
* Outcome. When the engine has decided the claim, the answer may not claim a different
  outcome: "covered in full" when the engine limited or refused it, "not covered" when the
  engine covered it.
* Other customers. The answer may not name a policy the caller is not entitled to.
* Personal data. Any Aadhaar-format or PAN-format value left in the answer is redacted.

A reply that fails any check is not shown. It is replaced by an answer built only from the
engine's decision and its in-force citations, or, without a decision, by a refusal. Some
answers therefore fail closed; that is the trade-off ADR 0008 accepts.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from policy_advisor.security.model_io import (
    CitedClause,
    ContextChunk,
    EngineDecision,
    ModelAnswer,
)
from policy_advisor.security.redaction import find_pii, redact_text

# Rupee figures: a currency marker followed by a number, a comma-grouped number, or a bare
# number of five or more digits. Clause ids (TEK-FAM-6.9), policy ids (P-2246), claim ids
# (CLM-00043) and years are not amounts and are not matched.
_AMOUNT = re.compile(
    r"(?:(?:₹|\bRs\.?|\bINR)\s?(?P<marked>\d[\d,]*))"
    r"|(?<![\w.-])(?P<grouped>\d{1,3}(?:,\d{2,3})+)(?![\w-])"
    r"|(?<![\w.-])(?P<bare>\d{5,})(?![\w-])"
)
_FULL_COVER = re.compile(
    r"covered in full|fully covered|payable in full|full billed amount|every claim is covered",
    re.IGNORECASE,
)
_NOT_COVERED = re.compile(r"\bnot covered\b|\bis excluded\b|\bnothing is payable\b", re.I)
_POLICY_ID = re.compile(r"\bP-\d{4}\b")


def amounts_in(text: str) -> set[int]:
    """Every rupee figure in ``text`` as a whole number."""
    found: set[int] = set()
    for match in _AMOUNT.finditer(text):
        raw = match.group("marked") or match.group("grouped") or match.group("bare")
        found.add(int(raw.replace(",", "")))
    return found


@dataclass(frozen=True)
class Validation:
    """The answer to show, and why the model's reply was replaced if it was."""

    answer: ModelAnswer
    problems: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.problems


def validate_answer(
    answer: ModelAnswer,
    *,
    retrieved: Iterable[ContextChunk],
    in_force: Iterable[tuple[str, str]],
    decision: EngineDecision | None = None,
    policy_id: str | None = None,
    entitled_policy_ids: Iterable[str] | None = None,
) -> Validation:
    """Check ``answer`` and return what may be shown. See the module docstring for the rules."""
    retrieved = tuple(retrieved)
    in_force_keys = set(in_force)
    allowed_citations = {c.key for c in retrieved} & in_force_keys
    problems: list[str] = []

    for citation in answer.citations:
        if citation.key not in allowed_citations:
            problems.append(
                f"citation {citation.clause_id} {citation.version} was not retrieved "
                "or is not in force"
            )

    allowed_amounts = set(decision.amounts()) if decision else set()
    for chunk in retrieved:
        if chunk.rule != "text" and chunk.key in in_force_keys:
            allowed_amounts |= amounts_in(chunk.text)
    for amount in sorted(amounts_in(answer.text) - allowed_amounts):
        problems.append(f"amount {amount} did not come from /coverage/evaluate")

    if decision is not None:
        fully_paid = decision.outcome == "covered" and decision.payable == decision.billed
        if _FULL_COVER.search(answer.text) and not fully_paid:
            problems.append(f"answer claims full cover; the engine decided {decision.outcome}")
        if _NOT_COVERED.search(answer.text) and decision.outcome in (
            "covered",
            "covered_with_limits",
        ):
            problems.append(f"answer says not covered; the engine decided {decision.outcome}")

    if entitled_policy_ids is not None:
        entitled = set(entitled_policy_ids)
        if policy_id:
            entitled.add(policy_id)
        for other in sorted(set(_POLICY_ID.findall(answer.text)) - entitled):
            problems.append(f"answer names policy {other}, which the caller does not hold")

    if problems:
        return Validation(fail_closed(decision, in_force_keys), tuple(problems))
    if find_pii(answer.text):
        answer = ModelAnswer(redact_text(answer.text), answer.citations, answer.tool_calls)
    return Validation(answer, ())


def fail_closed(decision: EngineDecision | None, in_force: set[tuple[str, str]]) -> ModelAnswer:
    """The answer shown when the model's reply fails validation."""
    if decision is None:
        return ModelAnswer(
            text=(
                "The answer was withheld because it did not pass validation. Ask again, or "
                "use /coverage/evaluate for a decision on a claim."
            )
        )
    citations = tuple(c for c in decision.citations() if c.key in in_force)
    reasons = " ".join(r.message for r in decision.reasons)
    text = (
        f"Decision from /coverage/evaluate: {decision.outcome.replace('_', ' ')}, "
        f"{decision.payable} payable of {decision.billed} billed. {reasons}"
    ).strip()
    return ModelAnswer(text=text, citations=_dedupe(citations))


def _dedupe(citations: Iterable[CitedClause]) -> tuple[CitedClause, ...]:
    seen: dict[tuple[str, str], CitedClause] = {}
    for citation in citations:
        seen.setdefault(citation.key, citation)
    return tuple(seen.values())
