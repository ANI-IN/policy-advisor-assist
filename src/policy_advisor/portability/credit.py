"""How much waiting-period credit a policy carries from earlier cover, by sum-insured slice.

The rule is the wording's continuity rule (clauses 6.3 and 6.4 of every synthetic wording),
the same one the rules engine applies when it decides a claim:

* Cover carried in by portability or migration counts as continuous cover before the
  policy's first term, but only up to the sum insured of that earlier cover (master circular
  paras 11 and 12(d)).
* Any increase in sum insured serves its own waiting periods from the date of the increase
  (para 10(c)). A late renewal breaks continuity and drops the earlier cover, and so does a
  gap longer than the grace period between prior cover and the cover after it: prior cover
  before such a gap is not counted, and ``ported_months`` counts only the unbroken run.

The report splits the term's sum insured into slices, one per sum-insured level of the
continuous chain (``rules.credits.slice_starts``), and says for each waiting period which
slices have served it on ``as_of``. The slice arithmetic is shared with the engine, so the
credit this report shows is the credit ``POST /coverage/evaluate`` applies.
"""

from __future__ import annotations

from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict

from policy_advisor.domain.clauses import MoratoriumParams, WaitingPeriodParams
from policy_advisor.domain.decision import Citation, Resolution, ResolvedClause
from policy_advisor.domain.policy import Policy, PriorCover
from policy_advisor.rules.credits import (
    CoverSegment,
    add_months,
    continuous_chain,
    grace_days,
    slice_starts,
)


class SliceCredit(BaseModel):
    """One slice of the sum insured: (``sum_insured_from``, ``sum_insured_to``]."""

    model_config = ConfigDict(frozen=True)

    sum_insured_from: int
    sum_insured_to: int
    cover_from: date
    served_on: date
    served: bool
    from_prior_cover: bool


class WaitingPeriodCredit(BaseModel):
    """One waiting period (or the moratorium) and the slices that have served it."""

    model_config = ConfigDict(frozen=True)

    code: str
    scope: str
    period: str
    citation: Citation
    slices: tuple[SliceCredit, ...]
    credited_sum_insured: int


class PortabilityCredit(BaseModel):
    """Credit carried from earlier cover for the policy term in force on ``as_of``."""

    model_config = ConfigDict(frozen=True)

    policy_id: str
    as_of: date
    term_no: int
    sum_insured: int
    prior_cover_counted: bool
    prior_cover: tuple[PriorCover, ...]
    ported_months: int
    ported_sum_insured: int
    fresh_sum_insured: int
    continuity_clause: Citation | None
    waiting_periods: tuple[WaitingPeriodCredit, ...]
    moratorium: WaitingPeriodCredit | None


def months_between(start: date, end: date) -> int:
    """Whole calendar months from ``start`` to ``end``; 0 when ``end`` is not after ``start``."""
    months = (end.year - start.year) * 12 + end.month - start.month
    if add_months(start, months) > end:
        months -= 1
    return max(months, 0)


def due_date(start: date, *, months: int | None = None, days: int | None = None) -> date:
    """The day a waiting period that began on ``start`` is served."""
    if months is not None:
        return add_months(start, months)
    if days is not None:
        return start + timedelta(days=days)
    raise ValueError("a waiting period has months or days")


def slice_credits(
    chain: list[CoverSegment],
    first_term_start: date,
    as_of: date,
    *,
    months: int | None = None,
    days: int | None = None,
) -> tuple[SliceCredit, ...]:
    """Each sum-insured slice, when its continuous cover began, and whether it has served."""
    slices: list[SliceCredit] = []
    lower = 0
    for level, start in slice_starts(chain):
        served_on = due_date(start, months=months, days=days)
        slices.append(
            SliceCredit(
                sum_insured_from=lower,
                sum_insured_to=level,
                cover_from=start,
                served_on=served_on,
                served=as_of >= served_on,
                from_prior_cover=start < first_term_start,
            )
        )
        lower = level
    return tuple(slices)


def credited_sum_insured(slices: tuple[SliceCredit, ...]) -> int:
    """The largest level whose slice has served the period; 0 when none has."""
    return max((s.sum_insured_to for s in slices if s.served), default=0)


def ported_sum_insured(chain: list[CoverSegment], first_term_start: date) -> int:
    """The sum insured that carries credit from earlier cover.

    It is the highest level whose continuous cover began before the policy's first term,
    so it never exceeds the earlier cover's sum insured or any sum insured held since.
    """
    return max(
        (level for level, start in slice_starts(chain) if start < first_term_start), default=0
    )


def _period(months: int | None, days: int | None) -> str:
    return f"{months} months" if months is not None else f"{days} days"


def waiting_period_credit(
    clause: ResolvedClause, chain: list[CoverSegment], first_term_start: date, as_of: date
) -> WaitingPeriodCredit:
    """The credit for one waiting-period clause, or for the moratorium clause."""
    params = clause.params
    if isinstance(params, WaitingPeriodParams):
        code, scope, months, days = params.code, params.scope, params.months, params.days
    elif isinstance(params, MoratoriumParams):
        code, scope, months, days = "moratorium", "moratorium", params.months, None
    else:
        raise TypeError(f"{clause.clause_id} is not a waiting period or the moratorium")
    slices = slice_credits(chain, first_term_start, as_of, months=months, days=days)
    return WaitingPeriodCredit(
        code=code,
        scope=scope,
        period=_period(months, days),
        citation=clause.citation,
        slices=slices,
        credited_sum_insured=credited_sum_insured(slices),
    )


def portability_credit(policy: Policy, resolution: Resolution) -> PortabilityCredit:
    """The credit report for the term in ``resolution`` (resolved for ``policy`` on its as_of)."""
    term = resolution.term
    as_of = resolution.as_of
    chain = continuous_chain(policy, term, grace=grace_days(resolution))
    first_term_start = policy.terms[0].start
    counted = chain[-1].start < first_term_start
    in_chain = {(segment.start, segment.end) for segment in chain}
    counted_prior = tuple(p for p in policy.prior_cover if (p.start, p.end) in in_chain)
    ported = ported_sum_insured(chain, first_term_start)
    continuity = resolution.with_rule("continuity_credit")
    moratorium = resolution.with_rule("moratorium")
    return PortabilityCredit(
        policy_id=policy.policy_id,
        as_of=as_of,
        term_no=term.term_no,
        sum_insured=term.sum_insured,
        prior_cover_counted=counted,
        prior_cover=counted_prior,
        ported_months=months_between(chain[-1].start, first_term_start),
        ported_sum_insured=ported,
        fresh_sum_insured=term.sum_insured - ported,
        continuity_clause=continuity[0].citation if continuity else None,
        waiting_periods=tuple(
            waiting_period_credit(clause, chain, first_term_start, as_of)
            for clause in resolution.with_rule("waiting_period")
        ),
        moratorium=(
            waiting_period_credit(moratorium[0], chain, first_term_start, as_of)
            if moratorium
            else None
        ),
    )
