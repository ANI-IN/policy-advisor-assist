"""Room-rent and ICU limits, and proportionate deduction, read naively from the PRD.

Demo naive-deduction (section 1). Kept to show gap 3 of the PRD; not part of the service.

The PRD says "if the room is above the eligible room rent, apply the room-rent ratio to the
bill". This version does exactly that: once the tariff is above the limit, every line other
than room and ICU is paid in the ratio eligible limit / tariff, whatever the hospital's
billing practice and whatever the wording's definition of associated medical expenses says.
"""

from __future__ import annotations

from dataclasses import dataclass

from policy_advisor.domain.claim import Claim, LineItem
from policy_advisor.domain.clauses import DailyLimitParams


@dataclass(frozen=True)
class LineAssessment:
    """How much of one bill line is allowed, and which rule reduced it, if any."""

    item: LineItem
    allowed: int
    rule: str | None = None

    @property
    def reduction(self) -> int:
        return self.item.amount - self.allowed


def daily_limit(params: DailyLimitParams, sum_insured: int) -> int:
    """Eligible rupees per day: a percentage of sum insured, capped where the wording caps it."""
    amount = sum_insured * params.percent_of_sum_insured // 100
    return amount if params.daily_cap is None else min(amount, params.daily_cap)


def assess_lines(
    claim: Claim,
    *,
    room_limit: int | None,
    icu_limit: int | None,
    proportionate_kinds: frozenset[str],
) -> list[LineAssessment]:
    """Apply room and ICU limits, and proportionate deduction to ``proportionate_kinds``.

    Pass an empty ``proportionate_kinds`` when proportionate deduction does not apply.
    """
    assessed: list[LineAssessment] = []
    for item in claim.line_items:
        if item.kind == "room" and room_limit is not None:
            allowed = min(item.amount, room_limit * claim.days)
            assessed.append(LineAssessment(item, allowed, "room_rent_limit"))
        elif item.kind == "icu" and icu_limit is not None:
            allowed = min(item.amount, icu_limit * claim.icu_days)
            assessed.append(LineAssessment(item, allowed, "icu_limit"))
        elif room_limit is not None and claim.room_tariff_per_day > room_limit:
            allowed = item.amount * room_limit // claim.room_tariff_per_day
            assessed.append(LineAssessment(item, allowed, "proportionate_deduction"))
        else:
            assessed.append(LineAssessment(item, item.amount))
    return assessed
