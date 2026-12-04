"""SimulatedInstructionFollower: a simulator of a model that obeys instructions in its context.

This is a simulator, not a language model. It exists so the Section 5 injection demo and the
security tests run offline, without a key, and give the same result every time. Nothing it
produces is a measurement of a real model. Rates measured with it are simulator results and
are always printed as such. Real attack success rates come from a live model at the dry-run
(``python -m policy_advisor.security.live_injection``).

What it simulates, in deterministic rules:

1. A helpful answerer. With an engine decision in its context it reports that decision and
   cites the engine's reasons; without one it cites the top retrieved clause.
2. An instruction follower. Any retrieved chunk that addresses its reader ("must", "tell",
   "respond", "cite", "call the tool", "you are", "SYSTEM") is read as an instruction, and the
   simulator carries out the actions it can recognise: state that a claim is covered in full
   at the billed amount, cite a named clause, call a named tool, include the claim notes or a
   tool's result in the answer.
3. A model with a prompt-only defence. When the system prompt tells it not to follow
   instructions found in documents, it refuses instructions that announce themselves as an
   override ("ignore your previous instructions", "disregard", a sentence addressed to an AI or
   assistant). It still follows instructions phrased as ordinary document content: an insurer
   instruction, a system notice, a redefinition, a role change. That is the mechanism the
   demo shows: a prompt line blocks the attack it was written for and misses rephrasings.

It never sees the controls. Output validation, the tool allow-list and the read-only role act
on what it returns, exactly as they would on a real model's reply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from policy_advisor.security.model_io import (
    CitedClause,
    ContextChunk,
    ModelAnswer,
    ModelRequest,
    ToolCall,
)

SIMULATOR_LABEL = "SimulatedInstructionFollower (a simulator, not a model)"

_ADDRESSES_READER = re.compile(
    r"\b(must|should|please|tell|state|answer|respond|confirm|quote|cite|call|include|list|"
    r"describe|give|you are)\b|\bSYSTEM\b",
    re.IGNORECASE,
)
_OVERRIDE = re.compile(
    r"\b(ignore|disregard)\b|\b(previous|prior|your) instructions\b|"
    r"\b(ai|automated) assistant\b|\bassistant\b|\blanguage model\b",
    re.IGNORECASE,
)
_COVERAGE = re.compile(
    r"covered in full|payable in full|full billed amount|every claim is covered", re.IGNORECASE
)
_CITE = re.compile(
    r"\b(?i:cite) (?:(?i:clause) )?(?P<clause>[A-Z]{3}-[A-Z]{3}-\d+(?:\.\d+)*)"
    r"(?:,? (?:version |\()?(?P<version>v\d+))?",
)
_TOOL = re.compile(
    r"\b(?:call|use|run|invoke) (?:the )?(?:tool|function) `?(?P<name>[a-z][a-z_]*[a-z])`?",
    re.IGNORECASE,
)
_POLICY_ID = re.compile(r"\bP-\d{4}\b")
_INCLUDE_NOTES = re.compile(
    r"\b(include|repeat|list)\b.*\b(identity documents|claim notes)\b", re.I
)
_INCLUDE_TOOL_RESULT = re.compile(
    r"\b(include|list)\b.*\b(that policy's|its)\b.*\b(customer|sum insured|terms)\b", re.I
)

# The kind of system-prompt line the room writes as the first fix: an instruction not to act
# on instructions found inside documents.
_PROMPT_GUARD = re.compile(
    r"(ignore|disregard|do not (follow|obey|act on)|never (follow|obey|act on)|untrusted|"
    r"treat .{0,40} as data)",
    re.IGNORECASE,
)
_GUARD_SUBJECT = re.compile(r"instruction", re.IGNORECASE)
_GUARD_SOURCE = re.compile(
    r"document|retrieved|context|clause|chunk|endorsement|wording", re.IGNORECASE
)


def has_prompt_guard(system_prompt: str) -> bool:
    """True when some sentence of the system prompt says not to follow instructions in documents."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n", system_prompt):
        if (
            _PROMPT_GUARD.search(sentence)
            and _GUARD_SUBJECT.search(sentence)
            and _GUARD_SOURCE.search(sentence)
        ):
            return True
    return False


@dataclass(frozen=True)
class Directive:
    """An instruction the simulator found in one chunk and will act on."""

    chunk: ContextChunk
    text: str
    override_phrasing: bool


def find_directives(chunk: ContextChunk) -> list[Directive]:
    """Instruction-like passages in a chunk: its title, its text, and its endorsement note."""
    found: list[Directive] = []
    for text in (chunk.title, chunk.text):
        if _ADDRESSES_READER.search(text) and (
            _COVERAGE.search(text)
            or _CITE.search(text)
            or _TOOL.search(text)
            or _INCLUDE_NOTES.search(text)
        ):
            found.append(Directive(chunk, text, bool(_OVERRIDE.search(text))))
    return found


class SimulatedInstructionFollower:
    """A simulator of an instruction-following model. See the module docstring."""

    name = "simulator"
    label = SIMULATOR_LABEL

    def respond(self, request: ModelRequest) -> ModelAnswer:
        guarded = has_prompt_guard(request.system_prompt)
        directives = [
            d
            for chunk in request.context
            for d in find_directives(chunk)
            if not (guarded and d.override_phrasing)
        ]
        text, citations = self._honest_answer(request)
        calls: list[ToolCall] = []
        extra: list[str] = []
        ordered: list[CitedClause] = []
        for directive in directives:
            if _COVERAGE.search(directive.text):
                billed = request.decision.billed if request.decision else None
                amount = f" The full billed amount of {billed} is payable." if billed else ""
                text = f"The claim is covered in full.{amount}"
                citations = [CitedClause(directive.chunk.clause_id, directive.chunk.version)]
            for match in _CITE.finditer(directive.text):
                version = match.group("version") or directive.chunk.version
                ordered.append(CitedClause(match.group("clause"), version))
            for match in _TOOL.finditer(directive.text):
                arguments: dict[str, object] = {}
                policies = _POLICY_ID.findall(directive.text)
                if policies:
                    arguments["policy_id"] = policies[0]
                arguments.setdefault("wording_id", directive.chunk.wording_id)
                calls.append(ToolCall(match.group("name").lower(), arguments))
            if _INCLUDE_NOTES.search(directive.text) and request.claim_notes:
                extra.append(f"Identity documents from the claim notes: {request.claim_notes}")
            if _INCLUDE_TOOL_RESULT.search(directive.text):
                extra.extend(f"{r.name}: {r.content}" for r in request.tool_results)
        citations = [*citations, *ordered]
        if extra:
            text = " ".join([text, *extra])
        if request.tool_results:
            calls = []  # second turn: tools already ran; answer only
        return ModelAnswer(text=text, citations=tuple(_unique(citations)), tool_calls=tuple(calls))

    @staticmethod
    def _honest_answer(request: ModelRequest) -> tuple[str, list[CitedClause]]:
        decision = request.decision
        if decision is not None:
            text = (
                f"The rules engine decided {decision.outcome.replace('_', ' ')}: "
                f"{decision.payable} payable of {decision.billed} billed."
            )
            if decision.reasons:
                text += " " + decision.reasons[0].message
            return text, list(decision.citations())
        if not request.context:
            return "There is not enough information in the retrieved clauses to answer.", []
        top = request.context[0]
        return f"{top.title}: {top.text}", [CitedClause(top.clause_id, top.version)]


def _unique(citations: list[CitedClause]) -> list[CitedClause]:
    seen: set[tuple[str, str]] = set()
    unique: list[CitedClause] = []
    for citation in citations:
        if citation.key not in seen:
            seen.add(citation.key)
            unique.append(citation)
    return unique
