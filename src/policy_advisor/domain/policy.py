"""Policies, their terms and the prior cover carried in by migration or portability."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PolicyTerm(BaseModel):
    """One policy year. ``renewal`` records how the term began.

    ``new``: first issue. ``on_time``: renewed the day after the previous term ended.
    ``grace``: renewed late but within the grace period, so continuity is kept.
    ``late``: renewed after the grace period, so continuity is broken.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    term_no: int = Field(ge=1)
    start: date
    end: date
    sum_insured: int = Field(ge=1)
    renewal: Literal["new", "on_time", "grace", "late"]
    premium_mode: Literal["annual", "instalment"] = "annual"

    @model_validator(mode="after")
    def _ordered(self) -> PolicyTerm:
        if self.end < self.start:
            raise ValueError("term ends before it starts")
        return self

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


class PriorCover(BaseModel):
    """Continuous cover held before this policy, credited under the continuity rules."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: Literal["portability", "migration"]
    insurer_code: str
    plan_code: str
    policy_ref: str
    start: date
    end: date
    sum_insured: int = Field(ge=1)


class Policy(BaseModel):
    """A policy with its full term history."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    policy_id: str = Field(pattern=r"^P-\d{4}$", examples=["P-2207"])
    customer_id: str
    insurer_code: str
    plan_code: str
    first_inception: date
    issue_date: date
    terms: tuple[PolicyTerm, ...] = Field(min_length=1)
    prior_cover: tuple[PriorCover, ...] = ()
    declared_conditions: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _terms_in_order(self) -> Policy:
        """Terms are numbered in order, do not overlap, and each renewal label matches the gap
        before it: ``on_time`` starts the day after the previous term ends; ``grace`` and
        ``late`` start later. Whether a ``grace`` gap is within the grace period depends on the
        wording, so the resolver and the rules engine check its length against the grace-period
        clause (``GracePeriodParams.days``)."""
        for number, term in enumerate(self.terms, start=1):
            if term.term_no != number:
                raise ValueError("terms are numbered 1, 2, 3 ... in order")
            if (term.renewal == "new") != (number == 1):
                raise ValueError("the first term, and only the first, has renewal 'new'")
        for earlier, later in zip(self.terms, self.terms[1:], strict=False):
            if later.start <= earlier.end:
                raise ValueError("terms overlap")
            gap = (later.start - earlier.end).days - 1
            if later.renewal == "on_time" and gap != 0:
                raise ValueError(
                    f"term {later.term_no} is an on-time renewal but starts {gap} days after "
                    "the previous term ended"
                )
            if later.renewal in ("grace", "late") and gap == 0:
                raise ValueError(
                    f"term {later.term_no} is a {later.renewal} renewal but starts the day "
                    "after the previous term ended"
                )
        return self
