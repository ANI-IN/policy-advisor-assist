"""Section 5 hooks on Section 3's advisor runtime (``app.state.advisor``).

``AdvisorRuntime.output_checks`` runs each check on the draft answer before its citations are
checked. ``redact_draft`` removes any Aadhaar-format or PAN-format value from the statements,
so ``/advisor/ask`` never returns one. It is the last line, after the model: the line that
keeps identifiers away from the model provider and the trace is the redaction of the question
and the passages before the model call (``AdvisorControls.before_model``), which the advisor
applies where it builds the prompt.

The second half of this module translates between the advisor's types and the controls' shapes
for ``AdvisorControls.after_model``, which ``/advisor/ask`` runs on every answer.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from policy_advisor.security.model_io import (
    CitedClause,
    ContextChunk,
    DecisionReason,
    EngineDecision,
    ModelAnswer,
    ModelRequest,
)
from policy_advisor.security.redaction import redact_text


def redact_draft(question: str, draft: Any, passages: Sequence[Any]) -> Any:
    """Output check: the draft with every statement's text redacted."""
    del question, passages
    statements = tuple(replace(s, text=redact_text(s.text)) for s in draft.statements)
    return replace(draft, statements=statements)


# Output controls on /advisor/ask -------------------------------------------------------------
#
# ``AdvisorControls.after_model`` works on the shapes in ``security.model_io``. The functions
# below translate the advisor's answer, its retrieved chunks, the clauses in force and the
# engine's decision into those shapes, and the fail-closed answer back, so ``ask()`` can call
# ``after_model`` on every turn with the same validation the injection harness measures.


@dataclass(frozen=True)
class OutputCheckInput:
    request: ModelRequest
    retrieved: tuple[ContextChunk, ...]
    in_force: frozenset[tuple[str, str]]


def output_check_input(
    question: str, scope: Any, hits: Sequence[Any], decision: Any | None
) -> OutputCheckInput:
    """``scope`` is the advisor's ``Scope``; ``hits`` its retrieval hits; ``decision`` the
    ``EvaluateResponse`` when the request carried a claim."""
    held: set[tuple[str, str, str | None]] = set()
    for hit in hits:
        held |= set(hit.chunk.holds)
    clauses = list(scope.clauses)
    retrieved = tuple(
        _context_chunk(c) for c in clauses if (c.clause_id, c.wording_id, c.endorsement_id) in held
    )
    in_force = frozenset((c.clause_id, c.version) for c in clauses)
    request = ModelRequest(
        system_prompt="",
        question=question,
        context=retrieved,
        decision=engine_decision_of(decision) if decision is not None else None,
    )
    return OutputCheckInput(request, retrieved, in_force)


def _context_chunk(clause: Any) -> ContextChunk:
    return ContextChunk(
        clause_id=clause.clause_id,
        version=clause.version,
        wording_id=clause.wording_id,
        title=clause.title,
        text=clause.text,
        endorsement_id=clause.endorsement_id,
        rule=clause.params.rule,
    )


def engine_decision_of(decision: Any) -> EngineDecision:
    """The engine's decision (``EvaluateResponse`` or ``Decision``) as the controls read it."""
    return EngineDecision(
        outcome=decision.outcome,
        billed=decision.billed,
        payable=decision.payable,
        claim_limit=decision.claim_limit,
        reasons=tuple(
            DecisionReason(r.message, r.citation.clause_id, r.citation.version, r.amount)
            for r in decision.reasons
        ),
    )


def model_answer_of(statements: Sequence[Any]) -> ModelAnswer:
    """The advisor's checked statements as one ``ModelAnswer``."""
    citations: dict[tuple[str, str], CitedClause] = {}
    for statement in statements:
        for citation in statement.citations:
            cited = CitedClause(citation.clause_id, citation.version)
            citations.setdefault(cited.key, cited)
    text = " ".join(s.text for s in statements)
    return ModelAnswer(text=text, citations=tuple(citations.values()))


def citations_of(answer: ModelAnswer, scope: Any, decision: Any | None) -> list[Any]:
    """The advisor ``Citation`` objects for the fail-closed answer's clauses."""
    wanted = {c.key for c in answer.citations}
    found: dict[tuple[str, str], Any] = {}
    sources = [r.citation for r in decision.reasons] if decision is not None else []
    sources += [c.citation for c in scope.clauses]
    for citation in sources:
        key = (citation.clause_id, citation.version)
        if key in wanted:
            found.setdefault(key, citation)
    return list(found.values())
