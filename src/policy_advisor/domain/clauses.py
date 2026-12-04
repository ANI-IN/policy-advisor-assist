"""Wordings, clauses and endorsements.

A wording is an immutable, versioned clause tree published by an insurer for one plan.
Each clause carries typed parameters (``params``) that the rules engine reads; the clause
text is for people and for retrieval, and the engine never reads it.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ClauseKind = Literal[
    "definition",
    "benefit",
    "exclusion",
    "exception",
    "sub_limit",
    "waiting_period",
    "condition",
]

LineKind = Literal[
    "room",
    "associated_medical_expense",
    "pharmacy_consumables",
    "implants_devices",
    "diagnostics",
    "icu",
]

#: Line kinds that are never deducted proportionately, whatever a wording's definition of
#: associated medical expenses lists (clause 5.3 with definition 1.2 of every synthetic wording).
PROPORTIONATE_EXEMPT_KINDS: frozenset[str] = frozenset(
    {"pharmacy_consumables", "implants_devices", "diagnostics", "icu"}
)

CLAUSE_ID_PATTERN = r"^[A-Z]{3}-[A-Z]{3}-\d+(\.\d+)*$"


class _Params(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TextParams(_Params):
    """A clause that people read but the engine does not evaluate."""

    rule: Literal["text"] = "text"


class WaitingPeriodParams(_Params):
    """A waiting period counted from the start of continuous cover.

    ``scope`` decides which claims it applies to: every claim (initial), claims whose
    condition is listed in ``categories`` (specific_disease), or claims for a condition the
    policyholder declared as pre-existing (pre_existing).
    """

    rule: Literal["waiting_period"] = "waiting_period"
    code: str
    scope: Literal["initial", "specific_disease", "pre_existing"]
    days: int | None = Field(default=None, ge=1)
    months: int | None = Field(default=None, ge=1)
    categories: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _one_duration(self) -> WaitingPeriodParams:
        if (self.days is None) == (self.months is None):
            raise ValueError("a waiting period has exactly one of days or months")
        return self


class ExclusionParams(_Params):
    """Claims whose condition category is listed are excluded unless an exception applies."""

    rule: Literal["exclusion"] = "exclusion"
    code: str
    categories: tuple[str, ...]


class ExceptionParams(_Params):
    """Carves categories (or accidents) back out of the parent exclusion or waiting period."""

    rule: Literal["exception"] = "exception"
    categories: tuple[str, ...] = ()
    accidents: bool = False


class DailyLimitParams(_Params):
    """A per-day limit as a percentage of sum insured, optionally capped in rupees."""

    rule: Literal["daily_limit"] = "daily_limit"
    applies_to: Literal["room", "icu"]
    percent_of_sum_insured: int = Field(ge=1, le=100)
    daily_cap: int | None = Field(default=None, ge=1)


class ClaimLimitParams(_Params):
    """A per-claim limit for the listed condition categories."""

    rule: Literal["claim_limit"] = "claim_limit"
    categories: tuple[str, ...]
    percent_of_sum_insured: int | None = Field(default=None, ge=1, le=100)
    cap: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _some_limit(self) -> ClaimLimitParams:
        if self.percent_of_sum_insured is None and self.cap is None:
            raise ValueError("a claim limit needs percent_of_sum_insured, cap or both")
        return self


class CoPayParams(_Params):
    """The share of every admissible claim the policyholder pays."""

    rule: Literal["co_pay"] = "co_pay"
    percent: int = Field(ge=0, le=100)


class AssociatedExpensesParams(_Params):
    """Definition of the line kinds that count as associated medical expenses."""

    rule: Literal["associated_expenses"] = "associated_expenses"
    kinds: tuple[LineKind, ...]

    @field_validator("kinds")
    @classmethod
    def _no_exempt_kinds(cls, kinds: tuple[LineKind, ...]) -> tuple[LineKind, ...]:
        """Pharmacy and consumables, implants and devices, diagnostics and ICU charges are
        never associated medical expenses, so a definition that lists one is rejected."""
        exempt = sorted(set(kinds) & PROPORTIONATE_EXEMPT_KINDS)
        if exempt:
            raise ValueError(
                "associated medical expenses cannot include exempt line kinds: " + ", ".join(exempt)
            )
        return kinds


class ProportionateDeductionParams(_Params):
    """Proportionate deduction applies only when the hospital bills by room category."""

    rule: Literal["proportionate_deduction"] = "proportionate_deduction"
    billing_practice: Literal["room_category"] = "room_category"


class GracePeriodParams(_Params):
    """Renewal grace period; cover during the gap exists only for instalment premiums."""

    rule: Literal["grace_period"] = "grace_period"
    days: int = Field(ge=0)
    cover_for_instalment_premiums: bool = True


class ContinuityCreditParams(_Params):
    """Credit for earlier continuous cover is limited to the earlier sum insured."""

    rule: Literal["continuity_credit"] = "continuity_credit"
    limit: Literal["previous_sum_insured"] = "previous_sum_insured"


class MoratoriumParams(_Params):
    """After this many months of continuous cover, non-disclosure cannot reduce a claim."""

    rule: Literal["moratorium"] = "moratorium"
    months: int = Field(ge=1)


ClauseParams = Annotated[
    TextParams
    | WaitingPeriodParams
    | ExclusionParams
    | ExceptionParams
    | DailyLimitParams
    | ClaimLimitParams
    | CoPayParams
    | AssociatedExpensesParams
    | ProportionateDeductionParams
    | GracePeriodParams
    | ContinuityCreditParams
    | MoratoriumParams,
    Field(discriminator="rule"),
]

_KINDS_FOR_RULE: dict[str, frozenset[str]] = {
    "waiting_period": frozenset({"waiting_period"}),
    "exclusion": frozenset({"exclusion"}),
    "exception": frozenset({"exception"}),
    "daily_limit": frozenset({"sub_limit"}),
    "claim_limit": frozenset({"sub_limit"}),
    "co_pay": frozenset({"condition", "sub_limit"}),
    "associated_expenses": frozenset({"definition"}),
    "proportionate_deduction": frozenset({"condition"}),
    "grace_period": frozenset({"condition"}),
    "continuity_credit": frozenset({"condition"}),
    "moratorium": frozenset({"condition"}),
}


class Clause(BaseModel):
    """One numbered clause of a wording."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    clause_id: str = Field(pattern=CLAUSE_ID_PATTERN, examples=["ALD-BAS-4.5"])
    parent_id: str | None = None
    kind: ClauseKind
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=8000)
    params: ClauseParams = Field(default_factory=TextParams)

    @model_validator(mode="after")
    def _rule_matches_kind(self) -> Clause:
        allowed = _KINDS_FOR_RULE.get(self.params.rule)
        if allowed is not None and self.kind not in allowed:
            raise ValueError(f"params rule {self.params.rule!r} cannot sit on a {self.kind} clause")
        return self


class Endorsement(BaseModel):
    """An insurer amendment to one clause of one wording version.

    ``replace`` swaps the target clause for ``clauses[0]`` (same id, same kind); ``add``
    introduces ``clauses[0]`` whose id is the target; ``replace_exception`` replaces the
    exception clauses under the target exclusion and leaves the exclusion itself in force.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    endorsement_id: str = Field(pattern=r"^END-[A-Z]{3}-[A-Z]{3}-\d{4}-\d{2}$")
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=8000)
    effective_from: date
    operation: Literal["replace", "add", "replace_exception"]
    target_clause_id: str = Field(pattern=CLAUSE_ID_PATTERN)
    clauses: tuple[Clause, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _shape(self) -> Endorsement:
        if self.operation in ("replace", "add"):
            if len(self.clauses) != 1 or self.clauses[0].clause_id != self.target_clause_id:
                raise ValueError(
                    f"{self.operation} carries exactly one clause whose id is the target clause id"
                )
        else:
            for clause in self.clauses:
                if clause.kind != "exception" or clause.parent_id != self.target_clause_id:
                    raise ValueError(
                        "replace_exception carries only exception clauses under the target"
                    )
        return self


class CisRow(BaseModel):
    """One row of the Customer Information Sheet."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    heading: str
    description: str
    clause_ids: tuple[str, ...] = ()


class WordingDocument(BaseModel):
    """The body of ``POST /wordings``: one wording version and any endorsements to it."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    synthetic_notice: str | None = Field(default=None, alias="_synthetic")
    insurer_code: str = Field(pattern=r"^[A-Z]{3}$", examples=["ALD"])
    insurer_name: str = Field(min_length=1, max_length=120)
    plan_code: str = Field(pattern=r"^[A-Z]{3}-[A-Z]{3}$", examples=["ALD-BAS"])
    plan_name: str = Field(min_length=1, max_length=120)
    version: str = Field(pattern=r"^v\d+$", examples=["v2"])
    effective_from: date
    effective_to: date | None = None
    clauses: tuple[Clause, ...] = Field(min_length=1)
    customer_information_sheet: tuple[CisRow, ...] = ()
    endorsements: tuple[Endorsement, ...] = ()

    @property
    def wording_id(self) -> str:
        return wording_id(self.plan_code, self.version)

    @model_validator(mode="after")
    def _tree(self) -> WordingDocument:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        ids = [c.clause_id for c in self.clauses]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"duplicate clause ids: {', '.join(duplicates)}")
        known = set(ids)
        for clause in self.clauses:
            if not clause.clause_id.startswith(self.plan_code + "-"):
                raise ValueError(f"clause {clause.clause_id} does not belong to {self.plan_code}")
            if clause.parent_id is not None and clause.parent_id not in known:
                raise ValueError(f"clause {clause.clause_id} has unknown parent {clause.parent_id}")
        endorsement_ids = [e.endorsement_id for e in self.endorsements]
        if len(set(endorsement_ids)) != len(endorsement_ids):
            raise ValueError("duplicate endorsement ids")
        return self


class WordingVersion(BaseModel):
    """A stored wording version with its endorsements, as the resolver sees it."""

    model_config = ConfigDict(frozen=True)

    wording_id: str
    insurer_code: str
    insurer_name: str
    plan_code: str
    plan_name: str
    version: str
    effective_from: date
    effective_to: date | None
    content_hash: str
    clauses: tuple[Clause, ...]
    endorsements: tuple[Endorsement, ...] = ()

    def in_force_on(self, day: date) -> bool:
        return self.effective_from <= day and (
            self.effective_to is None or day <= self.effective_to
        )


def wording_id(plan_code: str, version: str) -> str:
    """The public identifier of a wording version, for example ``ALD-BAS@v2``."""
    return f"{plan_code}@{version}"
