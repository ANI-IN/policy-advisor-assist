"""The claim input to ``POST /coverage/evaluate``. Amounts are whole rupees."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from policy_advisor.domain.clauses import LineKind

RoomCategory = Literal["general_ward", "twin_sharing", "single_private", "deluxe", "suite"]

#: Claim fields that may contain personal data and never enter an audit record.
PERSONAL_FIELDS: frozenset[str] = frozenset({"notes"})

#: Line-item fields that are free text for people. The engine never reads them, so audit
#: redactors may rewrite them; every other claim field is an engine input and is kept as given.
FREE_TEXT_LINE_FIELDS: frozenset[str] = frozenset({"description"})

DESCRIPTION_MAX_LENGTH = 200


class LineItem(BaseModel):
    """One line of the hospital bill, tagged by kind."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: LineKind
    description: str = Field(min_length=1, max_length=DESCRIPTION_MAX_LENGTH)
    amount: int = Field(ge=1, le=100_000_000)


class Claim(BaseModel):
    """A hospitalisation claim.

    ``condition_category`` and ``billing_practice`` are optional on purpose: when the
    engine needs one of them and it is missing, the decision is
    ``insufficient_information`` instead of a guess.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    policy_id: str = Field(pattern=r"^P-\d{4}$")
    admission_date: date
    days: int = Field(ge=1, le=365)
    condition_category: str | None = Field(default=None, max_length=80)
    accident: bool = False
    room_category: RoomCategory
    room_tariff_per_day: int = Field(ge=0, le=10_000_000)
    icu_days: int = Field(default=0, ge=0, le=365)
    billing_practice: Literal["room_category", "uniform"] | None = None
    non_disclosure_alleged: bool = False
    line_items: tuple[LineItem, ...] = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _icu_days(self) -> Claim:
        if self.icu_days > self.days:
            raise ValueError("icu_days cannot exceed days")
        if any(item.kind == "icu" for item in self.line_items) and self.icu_days == 0:
            raise ValueError("ICU line items need icu_days of at least 1")
        return self

    @property
    def billed(self) -> int:
        return sum(item.amount for item in self.line_items)
