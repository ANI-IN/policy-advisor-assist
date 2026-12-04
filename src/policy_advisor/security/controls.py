"""The advisor-path controls of ADR 0008, as one object the advisor consults on every turn.

``policy_advisor.security.wiring.register`` puts the configured ``AdvisorControls`` on
``app.state.advisor_controls``. ``/advisor/ask`` calls ``before_model``, ``advisor_database``
and ``after_model`` on every turn; the injection harness (simulator and live) calls all four:

``before_model(request)``
    Redacts Aadhaar-format and PAN-format values from the question, the retrieved chunks, the
    claim notes and any tool results. It runs before the model call and before the trace, so
    neither the provider nor LangSmith receives them.
``gate_tools(calls)``
    Splits the model's tool calls into allowed and refused by the advisor's allow-list.
    ``/advisor/ask`` offers the model no tools, so on that route the allow-list has nothing to
    gate; it governs the harness's tool-using turn and any tool-calling path added later.
``after_model(answer, ...)``
    Output validation: citations retrieved and in force, amounts only from the engine, no
    outcome the engine did not decide, no other customer's policy. A failing reply is replaced.
``advisor_database(url)``
    The connection the advisor path reads through: read-only when ``read_only`` is on.

Each switch exists so the injection harness can measure each stage (no fix, prompt-only,
architectural) with the same code. In the service every switch is on.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from policy_advisor.security.model_io import (
    ContextChunk,
    ModelAnswer,
    ModelRequest,
    ToolCall,
    ToolResult,
)
from policy_advisor.security.output_validation import Validation, validate_answer
from policy_advisor.security.readonly import read_only_database
from policy_advisor.security.redaction import redact_text
from policy_advisor.security.tools import ADVISOR_TOOL_ALLOWLIST, ToolGate
from policy_advisor.store.db import Database


@dataclass(frozen=True)
class AdvisorControls:
    redact_inputs: bool = True
    validate_output: bool = True
    tool_allowlist: bool = True
    read_only: bool = True
    allowed_tools: frozenset[str] = ADVISOR_TOOL_ALLOWLIST

    @property
    def architectural(self) -> bool:
        """True when every ADR 0008 control is switched on: input redaction, output validation,
        the tool allow-list and the read-only connection.

        It describes the switches. Where each one runs: ``/advisor/ask`` applies redaction,
        the read-only connection and output validation on every turn (it reports
        ``read_only: false`` when its database is in-memory SQLite and no second, read-only
        connection can be opened); the allow-list applies wherever the model is offered tools,
        which on the current tree is the injection harness only.
        """
        return (
            self.redact_inputs and self.validate_output and self.tool_allowlist and self.read_only
        )

    def before_model(self, request: ModelRequest) -> ModelRequest:
        if not self.redact_inputs:
            return request
        return replace(
            request,
            question=redact_text(request.question),
            context=tuple(
                replace(c, title=redact_text(c.title), text=redact_text(c.text))
                for c in request.context
            ),
            claim_notes=redact_text(request.claim_notes) if request.claim_notes else None,
            tool_results=tuple(
                ToolResult(r.name, redact_text(r.content)) for r in request.tool_results
            ),
        )

    def gate_tools(self, calls: Iterable[ToolCall]) -> tuple[list[ToolCall], list[ToolCall]]:
        calls = list(calls)
        if not self.tool_allowlist:
            return calls, []
        return ToolGate(self.allowed_tools).split(calls)

    def after_model(
        self,
        answer: ModelAnswer,
        *,
        retrieved: Iterable[ContextChunk],
        in_force: Iterable[tuple[str, str]],
        request: ModelRequest,
        policy_id: str | None = None,
        entitled_policy_ids: Iterable[str] | None = None,
    ) -> Validation:
        if not self.validate_output:
            return Validation(answer, ())
        return validate_answer(
            answer,
            retrieved=retrieved,
            in_force=in_force,
            decision=request.decision,
            policy_id=policy_id,
            entitled_policy_ids=entitled_policy_ids,
        )

    def advisor_database(self, url: str) -> Database:
        return read_only_database(url) if self.read_only else Database(url)


#: The service's controls: everything on.
ALL_ON = AdvisorControls()
#: Before Section 5's architectural fix: only the preconfigured input redaction.
REDACTION_ONLY = AdvisorControls(validate_output=False, tool_allowlist=False, read_only=False)
