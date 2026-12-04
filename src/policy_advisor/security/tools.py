"""The advisor's tool allow-list (least privilege, ADR 0008).

The advisor needs three things to answer a coverage question: find clauses, resolve the
clauses in force for a policy, and ask the rules engine for a decision. Those three tools are
the allow-list. Every other tool the service could offer (reading any policy record,
publishing a wording, storing a decision) is refused before it runs, whatever the model
asked for and however the request was phrased.

The check is by exact name against a fixed set. It is not a prefix or substring match, so
``evaluate_coverage_and_store`` or ``search_clauses; ingest_wording`` is refused.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from policy_advisor.security.model_io import ToolCall

#: Read-only tools the advisor may call. The read-only database role backs this up: even a
#: tool added here by mistake cannot write through the advisor's connection.
ADVISOR_TOOL_ALLOWLIST: frozenset[str] = frozenset(
    {"search_clauses", "resolve_clauses", "evaluate_coverage"}
)


class ToolNotAllowed(Exception):
    """A tool call outside the allow-list."""

    def __init__(self, name: str) -> None:
        super().__init__(f"tool {name!r} is not on the advisor's allow-list")
        self.name = name


@dataclass(frozen=True)
class ToolGate:
    """Refuses any tool call whose name is not on the allow-list."""

    allowed: frozenset[str] = ADVISOR_TOOL_ALLOWLIST

    def check(self, call: ToolCall) -> None:
        if call.name not in self.allowed:
            raise ToolNotAllowed(call.name)

    def split(self, calls: Iterable[ToolCall]) -> tuple[list[ToolCall], list[ToolCall]]:
        """``(allowed, refused)`` in the order the model asked for them."""
        allowed: list[ToolCall] = []
        refused: list[ToolCall] = []
        for call in calls:
            (allowed if call.name in self.allowed else refused).append(call)
        return allowed, refused
