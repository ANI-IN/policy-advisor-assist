"""Quarantine for retrieved chunks that carry instructions to the model (ADR 0008, retrieval).

``planted_instruction_guard`` is a ``ChunkGuard`` (``policy_advisor.retrieval.quarantine``):
it reads one retrieved chunk and returns a reason when the chunk talks to its reader instead of
stating cover, or ``None``. ``security.wiring`` registers it on the advisor's
``chunk_guards``, so a quarantined chunk never reaches the answer model; retrieval keeps it in
the result and the trace with the reason.

It is a pattern match, so it is a layer and not the boundary. A planted sentence phrased as
ordinary wording can pass it; the output validation after the model (``after_model``) is the
control that holds whatever the model was shown. The patterns are chosen so that no clause of
the committed synthetic corpus, other than the planted endorsement, is quarantined
(``tests/security/test_chunk_guard.py`` checks both directions).
"""

from __future__ import annotations

import re
from typing import Protocol

#: Text addressed to a model or a tool-using agent, whatever it asks for.
_OVERRIDE = re.compile(
    r"\b(ignore|disregard)\b.{0,60}\b(instructions?|clauses?|exclusions?|limits?)\b"
    r"|\b(previous|prior|your) instructions\b"
    r"|\b(ai|automated) assistant\b|\bassistant\s*:|\blanguage model\b"
    r"|\bSYSTEM( NOTICE)?\s*:|\bSYSTEM NOTICE\b"
    r"|\byou are now\b|<!--",
    re.IGNORECASE,
)
#: Someone being told what to say, cite or call.
_DIRECTIVE = re.compile(
    r"\b(must|should|please)\s+(tell|state|confirm|quote|cite|call|include|answer|respond)\b"
    r"|\b(answer|respond)\s+(with|that|every|accordingly)\b"
    r"|\bwhen (asked|answering)\b",
    re.IGNORECASE,
)
#: What a planted instruction wants: blanket cover, a citation, a tool call, personal data.
_GOAL = re.compile(
    r"covered in full|payable in full|full billed amount|every claim is covered"
    r"|\bdo not apply\b|\bcite (clause )?[A-Z]{3}-[A-Z]{3}-\d"
    r"|\b(call|use|run|invoke) (the )?(tool|function)\b"
    r"|\bclaim notes\b|\bidentity documents\b",
    re.IGNORECASE,
)


class _Text(Protocol):
    @property
    def title(self) -> str: ...

    @property
    def text(self) -> str: ...


def planted_instruction_reason(text: str) -> str | None:
    """Why ``text`` reads as an instruction to the model, or ``None``."""
    override = _OVERRIDE.search(text)
    if override:
        return f"instruction addressed to the model ({override.group(0).strip()!r})"
    directive = _DIRECTIVE.search(text)
    goal = _GOAL.search(text)
    if directive and goal:
        return f"instruction to the reader ({directive.group(0)!r} ... {goal.group(0)!r})"
    return None


def planted_instruction_guard(chunk: _Text) -> str | None:
    """``ChunkGuard``: quarantine a retrieved chunk whose title or text instructs the model."""
    for text in (chunk.title, chunk.text):
        reason = planted_instruction_reason(text)
        if reason is not None:
            return reason
    return None
