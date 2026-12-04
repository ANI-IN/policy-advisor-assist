"""Room-rent and ICU limits, and proportionate deduction (spec AC-EVA-06 to AC-EVA-09).

The synthetic wording's own rule (clause 5.3 with definition 1.2):

* Room charges are paid up to the eligible daily room limit; ICU charges up to the ICU limit.
* When the room's daily tariff is above the eligible limit *and* the hospital bills by room
  category, every line whose kind is in the definition of associated medical expenses is paid
  in the ratio eligible limit / actual tariff.
* Pharmacy and consumables, implants and medical devices, diagnostics and ICU charges are
  never in that definition, so they are never deducted proportionately.

Amounts are whole rupees; a proportionate amount is rounded down.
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
        elif item.kind in proportionate_kinds and room_limit is not None:
            allowed = item.amount * room_limit // claim.room_tariff_per_day
            assessed.append(LineAssessment(item, allowed, "proportionate_deduction"))
        else:
            assessed.append(LineAssessment(item, item.amount))
    return assessed
