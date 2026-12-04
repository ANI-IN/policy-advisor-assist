"""Portability credit for waiting periods.

When a customer ports a policy from another insurer (or migrates between plans), the
waiting periods they already served are credited on the new policy. This module computes
that credit for every waiting period and for the moratorium, following the IRDAI master
circular on health insurance (paras 10(c), 11 and 12(d)): credit is carried over only up to
the previous sum insured, and any increase in sum insured serves fresh waiting periods.

The report is returned by ``GET /policies/{policy_id}/portability-credit``.
"""

from __future__ import annotations

from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict

from policy_advisor.domain.clauses import MoratoriumParams, WaitingPeriodParams
from policy_advisor.domain.decision import Citation, Resolution, ResolvedClause
from policy_advisor.domain.policy import Policy, PriorCover
from policy_advisor.rules.credits import CoverSegment, add_months, continuous_chain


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
    """Whether the waiting period has been served on ``as_of``.

    The chain is continuous cover, ported cover included, so the waiting period runs from
    the start of the chain and the credit applies to the policy's sum insured.
    """
    start = chain[-1].start
    served_on = due_date(start, months=months, days=days)
    return (
        SliceCredit(
            sum_insured_from=0,
            sum_insured_to=chain[0].sum_insured,
            cover_from=start,
            served_on=served_on,
            served=as_of >= served_on,
            from_prior_cover=start < first_term_start,
        ),
    )


def credited_sum_insured(slices: tuple[SliceCredit, ...]) -> int:
    """The largest level whose slice has served the period; 0 when none has."""
    return max((s.sum_insured_to for s in slices if s.served), default=0)


def ported_sum_insured(chain: list[CoverSegment], first_term_start: date) -> int:
    """The sum insured that carries credit from earlier cover, limited to the previous sum
    insured as paras 10(c) and 12(d) require."""
    if chain[-1].start < first_term_start:
        return chain[0].sum_insured
    return 0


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


def portability_credit(
    policy: Policy, resolution: Resolution, *, group_policy: bool = False
) -> PortabilityCredit:
    """The credit report for the term in ``resolution`` (resolved for ``policy`` on its as_of).

    ``group_policy``: a member moving from a group health policy to an individual policy
    keeps credit from the group scheme's first inception.
    """
    term = resolution.term
    as_of = resolution.as_of
    chain = continuous_chain(policy, term)
    if group_policy:
        chain = [*chain, CoverSegment(policy.first_inception, policy.issue_date, term.sum_insured)]
    first_term_start = policy.terms[0].start
    counted = chain[-1].start < first_term_start
    ported = ported_sum_insured(chain, first_term_start)
    continuity = resolution.with_rule("continuity_credit")
    moratorium = resolution.with_rule("moratorium")
    return PortabilityCredit(
        policy_id=policy.policy_id,
        as_of=as_of,
        term_no=term.term_no,
        sum_insured=term.sum_insured,
        prior_cover_counted=counted,
        prior_cover=policy.prior_cover if counted else (),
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
