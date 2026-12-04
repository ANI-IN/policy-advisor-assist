"""Audit records: enough to replay a decision exactly, and no personal data."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from policy_advisor.domain.decision import Citation, Decision, Outcome


class ClauseUse(BaseModel):
    """One resolved clause the decision was made under, fingerprinted."""

    model_config = ConfigDict(frozen=True)

    citation: Citation
    content_hash: str


class ResolutionSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    wording_id: str
    version: str
    term_no: int
    term_start: date
    in_grace_gap: bool
    endorsements_applied: tuple[str, ...]


class AuditRecord(BaseModel):
    """Stored for every ``POST /coverage/evaluate`` decision.

    ``claim`` is the claim input without its personal fields (claim notes). ``clauses``
    lists every clause in force with a content hash, so a replay can say exactly which
    clause changed if a decision no longer reproduces.
    """

    model_config = ConfigDict(frozen=True)

    decision_id: str
    recorded_at: datetime
    caller_id: str
    claim: dict[str, Any]
    resolution: ResolutionSummary
    clauses: tuple[ClauseUse, ...]
    decision: Decision


class ReplayResult(BaseModel):
    """The outcome of ``POST /audit/{decision_id}/replay``."""

    model_config = ConfigDict(frozen=True)

    decision_id: str
    matches: bool
    original_outcome: Outcome
    replayed_outcome: Outcome
    original_payable: int
    replayed_payable: int
    differences: tuple[str, ...]
    changed_clauses: tuple[Citation, ...]
