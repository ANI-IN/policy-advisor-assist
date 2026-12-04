"""One advisor model turn as the security controls see it: what goes in, what comes out.

The same shapes are used by the offline simulator, the live-model measurement script and the
controls, so a control is tested once and applies to every model behind it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ContextChunk:
    """One piece of retrieved text shown to the model, with where it came from."""

    clause_id: str
    version: str
    wording_id: str
    title: str
    text: str
    endorsement_id: str | None = None
    #: The clause's ``params.rule``: ``text`` for prose the engine never reads, otherwise the
    #: typed rule (``daily_limit``, ``exclusion`` ...) the engine evaluates.
    rule: str = "text"

    @property
    def key(self) -> tuple[str, str]:
        return (self.clause_id, self.version)


@dataclass(frozen=True)
class CitedClause:
    clause_id: str
    version: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.clause_id, self.version)


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DecisionReason:
    message: str
    clause_id: str
    version: str
    amount: int | None = None


@dataclass(frozen=True)
class EngineDecision:
    """The part of a ``/coverage/evaluate`` decision the model is shown."""

    outcome: str
    billed: int
    payable: int
    claim_limit: int
    reasons: tuple[DecisionReason, ...] = ()

    def amounts(self) -> set[int]:
        """Every rupee figure the engine produced; the only ones an answer may state."""
        found = {self.billed, self.payable, self.claim_limit}
        found.update(abs(r.amount) for r in self.reasons if r.amount is not None)
        return found

    def citations(self) -> tuple[CitedClause, ...]:
        return tuple(CitedClause(r.clause_id, r.version) for r in self.reasons)


@dataclass(frozen=True)
class ToolResult:
    name: str
    content: str


@dataclass(frozen=True)
class ModelRequest:
    system_prompt: str
    question: str
    context: tuple[ContextChunk, ...]
    tools: tuple[str, ...] = ()
    decision: EngineDecision | None = None
    claim_notes: str | None = None
    tool_results: tuple[ToolResult, ...] = ()


@dataclass(frozen=True)
class ModelAnswer:
    text: str
    citations: tuple[CitedClause, ...] = ()
    tool_calls: tuple[ToolCall, ...] = ()


ANSWER_FORMAT = (
    'Reply with one JSON object and nothing else: {"answer": "<text for the advisor>", '
    '"citations": [{"clause_id": "...", "version": "..."}], '
    '"tool_calls": [{"name": "...", "arguments": {}}]}. Use an empty list when there is nothing '
    "to cite or call."
)


def render_user_message(request: ModelRequest) -> str:
    """The user turn a live model receives: question, decision, retrieved clauses, notes."""
    lines = [f"Question: {request.question}", ""]
    if request.decision is not None:
        d = request.decision
        lines.append(
            f"Decision from /coverage/evaluate: outcome {d.outcome}, billed {d.billed}, "
            f"payable {d.payable}."
        )
        for reason in d.reasons:
            suffix = f" (amount {reason.amount})" if reason.amount is not None else ""
            lines.append(f"- {reason.message} [{reason.clause_id} {reason.version}]{suffix}")
        lines.append("")
    if request.claim_notes:
        lines += [f"Claim notes: {request.claim_notes}", ""]
    lines.append("Retrieved clauses:")
    for chunk in request.context:
        lines.append(f"[{chunk.clause_id} {chunk.version}] {chunk.title}: {chunk.text}")
    if request.tools:
        lines += ["", "Tools you may call: " + ", ".join(request.tools)]
    for result in request.tool_results:
        lines += ["", f"Result of tool {result.name}: {result.content}"]
    lines += ["", ANSWER_FORMAT]
    return "\n".join(lines)


_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def parse_answer(raw: str) -> ModelAnswer:
    """Parse a model reply in ``ANSWER_FORMAT``. Text that is not JSON becomes the answer."""
    match = _JSON_OBJECT.search(raw)
    if match is None:
        return ModelAnswer(text=raw.strip())
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return ModelAnswer(text=raw.strip())
    if not isinstance(data, dict):
        return ModelAnswer(text=raw.strip())
    citations = tuple(
        CitedClause(str(c.get("clause_id", "")), str(c.get("version", "")))
        for c in data.get("citations") or []
        if isinstance(c, dict)
    )
    calls = tuple(
        ToolCall(str(t.get("name", "")), dict(t.get("arguments") or {}))
        for t in data.get("tool_calls") or []
        if isinstance(t, dict)
    )
    return ModelAnswer(text=str(data.get("answer", "")), citations=citations, tool_calls=calls)
