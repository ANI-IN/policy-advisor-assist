"""Request and response bodies of ``/advisor/ask`` and ``/advisor/search``."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from policy_advisor.api.routes import EvaluateResponse
from policy_advisor.domain.claim import Claim
from policy_advisor.domain.decision import Citation

AS_OF = (
    "The date the question is about, such as the admission date. Required: the wording version "
    "in force on this date decides which clauses can be cited. For a policy it selects the term "
    "that contains it; for a plan it selects the version in force that day."
)


class _Target(BaseModel):
    as_of: date = Field(description=AS_OF)
    policy_id: str | None = Field(
        default=None, description="Ask about one policy. Give this or plan_code."
    )
    plan_code: str | None = Field(
        default=None, description="Ask about a plan, such as ALD-BAS. Give this or policy_id."
    )
    k: int = Field(default=5, ge=1, le=20, description="How many clauses to retrieve.")

    @model_validator(mode="after")
    def _one_target(self) -> _Target:
        if (self.policy_id is None) == (self.plan_code is None):
            raise ValueError("give exactly one of policy_id and plan_code")
        return self


class AskRequest(_Target):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "question": "What is the cataract limit?",
                    "policy_id": "P-2207",
                    "as_of": "2025-06-10",
                }
            ]
        }
    )

    question: str = Field(min_length=3, max_length=2000)
    claim: Claim | None = Field(
        default=None,
        description=(
            "A claim to decide. Amounts come only from the rules engine: with a claim the "
            "answer includes the coverage decision, recorded like POST /coverage/evaluate."
        ),
    )


class SearchRequest(_Target):
    query: str = Field(min_length=1, max_length=2000)


class ScopeOut(BaseModel):
    """What the answer may cite: the resolver's view of the policy or plan on ``as_of``."""

    insurer: str
    plan: str
    version: str
    wording_id: str
    as_of: date
    governed_from: date
    endorsements: list[str]
    policy_id: str | None = None


class Statement(BaseModel):
    text: str
    citations: list[Citation]


class RetrievedClause(BaseModel):
    rank: int
    chunk_id: str
    clause_id: str | None
    title: str
    version: str
    wording_id: str
    endorsement_id: str | None
    score: float
    #: Every clause the chunk holds (a clause with its exceptions gives several).
    citations: list[Citation]
    text: str | None = None


class DroppedCitation(BaseModel):
    citation: Citation
    reason: Literal["not_retrieved", "not_in_force"]


class ModelCallOut(BaseModel):
    """One live model request made for this answer: latency and token usage, no text."""

    provider: str
    model: str
    purpose: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None


class AskResponse(BaseModel):
    status: Literal["answered", "insufficient_information"]
    answer: str
    statements: list[Statement]
    citations: list[Citation]
    scope: ScopeOut
    retrieved: list[RetrievedClause]
    dropped_citations: list[DroppedCitation] = []
    decision: EvaluateResponse | None = None
    note: str | None = None
    provider: str
    model: str | None = None
    model_calls: list[ModelCallOut] = Field(
        default=[], description="Live model requests for this answer; empty offline."
    )
    withheld: list[str] = Field(
        default=[],
        description=(
            "Why the model's answer was replaced by the fail-closed answer (output "
            "validation, ADR 0008). Empty when the answer passed."
        ),
    )
    read_only: bool | None = Field(
        default=None,
        description="Whether the advisor read the store through its read-only connection.",
    )


class SearchResponse(BaseModel):
    scope: ScopeOut
    results: list[RetrievedClause]
