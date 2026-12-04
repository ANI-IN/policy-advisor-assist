"""Resolved clauses and coverage decisions."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from policy_advisor.domain.clauses import Clause, ClauseKind, ClauseParams
from policy_advisor.domain.policy import PolicyTerm

Outcome = Literal["covered", "covered_with_limits", "not_covered", "insufficient_information"]


class Citation(BaseModel):
    """Where a reason comes from: a clause at a wording version, possibly via an endorsement."""

    model_config = ConfigDict(frozen=True)

    clause_id: str
    version: str
    wording_id: str
    endorsement_id: str | None = None


class ResolvedClause(BaseModel):
    """A clause as it applies to one policy term, with its provenance."""

    model_config = ConfigDict(frozen=True)

    clause_id: str
    parent_id: str | None
    kind: ClauseKind
    title: str
    text: str
    params: ClauseParams
    version: str
    wording_id: str
    endorsement_id: str | None = None

    @classmethod
    def from_clause(
        cls, clause: Clause, *, version: str, wording_id: str, endorsement_id: str | None = None
    ) -> ResolvedClause:
        return cls(
            clause_id=clause.clause_id,
            parent_id=clause.parent_id,
            kind=clause.kind,
            title=clause.title,
            text=clause.text,
            params=clause.params,
            version=version,
            wording_id=wording_id,
            endorsement_id=endorsement_id,
        )

    @property
    def citation(self) -> Citation:
        return Citation(
            clause_id=self.clause_id,
            version=self.version,
            wording_id=self.wording_id,
            endorsement_id=self.endorsement_id,
        )


class Resolution(BaseModel):
    """The clauses in force for one policy on one date, and the term that decided them."""

    model_config = ConfigDict(frozen=True)

    policy_id: str
    as_of: date
    term: PolicyTerm
    in_grace_gap: bool = False
    wording_id: str
    insurer_code: str
    plan_code: str
    version: str
    endorsements_applied: tuple[str, ...] = ()
    clauses: tuple[ResolvedClause, ...]

    def with_rule(self, rule: str) -> list[ResolvedClause]:
        """Clauses whose typed parameters carry this rule, in document order."""
        return [c for c in self.clauses if c.params.rule == rule]

    def children(self, parent_id: str) -> list[ResolvedClause]:
        return [c for c in self.clauses if c.parent_id == parent_id]


class Reason(BaseModel):
    """One step of a decision the advisor can read, with the clause that justifies it.

    ``amount`` is the rupee effect of the step on the payable amount (negative for a
    reduction), or ``None`` when the step does not change the amount.
    """

    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    citation: Citation
    amount: int | None = None


class TraceStep(BaseModel):
    """One rule the engine evaluated, kept in the audit record."""

    model_config = ConfigDict(frozen=True)

    step: str
    result: str
    citation: Citation | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class Decision(BaseModel):
    """What the engine decided for one claim.

    ``claim_limit`` is the most the claim can receive before co-pay: the sum insured
    available after waiting-period credit, reduced by any per-condition limit. It is 0 when
    nothing is payable.
    """

    model_config = ConfigDict(frozen=True)

    policy_id: str
    admission_date: date
    wording_id: str
    term_no: int
    outcome: Outcome
    billed: int
    claim_limit: int
    pre_copay_payable: int
    payable: int
    reasons: tuple[Reason, ...]
    missing_information: tuple[str, ...] = ()
    trace: tuple[TraceStep, ...] = ()
