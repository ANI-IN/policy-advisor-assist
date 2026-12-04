"""Continuity of cover and waiting-period credit, split by sum-insured slice.

The wording's continuity rule (clauses 6.3 and 6.4 of every synthetic wording):

* A renewal on time or within the grace period keeps continuity. A late renewal breaks it.
* Cover carried in by migration or portability counts as continuous cover before the
  policy's first term, as long as it ran up to the first term (or to the next prior cover)
  with no gap longer than the grace period. A longer gap breaks continuity like a late
  renewal: the cover before it earns no credit.
* Credit for earlier cover applies only up to the sum insured of that earlier cover. Any
  increase in sum insured starts its own waiting periods from the date of the increase.

So each sum-insured *level* has its own start date: the start of the longest unbroken run of
cover, ending with the current term, in which every segment insured at least that level.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from policy_advisor.domain.clauses import GracePeriodParams
from policy_advisor.domain.decision import Resolution
from policy_advisor.domain.policy import Policy, PolicyTerm


@dataclass(frozen=True)
class CoverSegment:
    start: date
    end: date
    sum_insured: int


def add_months(day: date, months: int) -> date:
    """Calendar month arithmetic; the 31st becomes the last day of a shorter month."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def gap_days(earlier_end: date, later_start: date) -> int:
    """Days without cover between one segment's last day and the next segment's first day."""
    return (later_start - earlier_end).days - 1


def grace_days(resolution: Resolution) -> int | None:
    """The grace period of the resolved wording in days, or None when it has no such clause."""
    for clause in resolution.with_rule("grace_period"):
        if isinstance(clause.params, GracePeriodParams):
            return clause.params.days
    return None


def continuous_chain(
    policy: Policy, term: PolicyTerm, *, grace: int | None = None
) -> list[CoverSegment]:
    """Unbroken cover ending with ``term``, latest segment first.

    ``grace`` is the wording's grace period in days (``grace_days``). The chain stops at the
    first break in cover:

    * a late renewal, or a gap between two terms longer than ``grace`` (when given);
    * a gap between prior cover and the next segment (the first term, or later prior cover)
      longer than ``grace``, or any gap at all when the wording has no grace period. Prior
      cover before such a gap earns no credit, exactly as terms before a late renewal earn
      none (spec AC-CRD-02 and AC-CRD-03).
    """
    chain: list[CoverSegment] = []
    next_start: date | None = None
    for candidate in reversed(policy.terms):
        if candidate.start > term.start:
            continue
        if (
            grace is not None
            and next_start is not None
            and gap_days(candidate.end, next_start) > grace
        ):
            return chain
        chain.append(CoverSegment(candidate.start, candidate.end, candidate.sum_insured))
        if candidate.renewal == "late":
            return chain
        next_start = candidate.start
    allowed = grace or 0
    for prior in sorted(policy.prior_cover, key=lambda p: p.start, reverse=True):
        if next_start is not None and gap_days(prior.end, next_start) > allowed:
            break
        chain.append(CoverSegment(prior.start, prior.end, prior.sum_insured))
        next_start = prior.start if next_start is None else min(next_start, prior.start)
    return chain


def slice_starts(chain: list[CoverSegment]) -> list[tuple[int, date]]:
    """For each sum-insured level up to the current one, when continuous cover at it began."""
    current = chain[0].sum_insured
    levels = sorted({min(segment.sum_insured, current) for segment in chain})
    starts: list[tuple[int, date]] = []
    for level in levels:
        start = chain[0].start
        for segment in chain:
            if segment.sum_insured < level:
                break
            start = segment.start
        starts.append((level, start))
    return starts


def credited_sum_insured(
    chain: list[CoverSegment],
    admission: date,
    *,
    months: int | None = None,
    days: int | None = None,
) -> int:
    """The largest sum-insured level whose waiting period was served by ``admission``.

    A waiting period of ``days`` is served on the day ``start + days``; one of ``months`` on
    the same calendar day ``months`` later. Returns 0 when no level has served it.
    """
    credited = 0
    for level, start in slice_starts(chain):
        if months is not None:
            served_on = add_months(start, months)
        elif days is not None:
            served_on = start + timedelta(days=days)
        else:
            raise ValueError("give months or days")
        if admission >= served_on:
            credited = max(credited, level)
    return credited
