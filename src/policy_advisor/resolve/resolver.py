"""As-of resolution: which clauses governed a policy on a given date (ticket T2).

The rule, from the wording's governing-version condition and spec AC-RES-02 and AC-RES-03:

1. Find the policy term that contains the date. A date between a term's end and a renewal
   made within the grace period belongs to the earlier term, flagged ``in_grace_gap``. The
   renewal counts as within the grace period only if the gap is no longer than the governing
   wording's grace-period clause allows.
2. The term is governed by the wording version that was in force on the term's start date,
   not the latest version and not the version in force on the requested date.
3. An endorsement applies to the term only if its effective date is on or before the term's
   start date. An endorsement published mid-term waits for the next term.
4. Applicable endorsements are applied in effective-date order (endorsement id breaks ties).
   ``replace_exception`` swaps the exceptions under an exclusion and leaves the exclusion in
   force (AC-RES-05).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from policy_advisor.domain.clauses import Endorsement, GracePeriodParams, WordingVersion
from policy_advisor.domain.decision import Resolution, ResolvedClause
from policy_advisor.domain.errors import NotInForce, NoWordingInForce
from policy_advisor.domain.policy import Policy, PolicyTerm


def find_term(policy: Policy, as_of: date) -> tuple[PolicyTerm, bool]:
    """Return the term that governs ``as_of`` and whether the date falls in a grace gap."""
    for term in policy.terms:
        if term.contains(as_of):
            return term, False
    earlier = [t for t in policy.terms if t.end < as_of]
    later = [t for t in policy.terms if t.start > as_of]
    if earlier and later and later[0].renewal == "grace":
        return earlier[-1], True
    raise NotInForce(f"policy {policy.policy_id} has no term in force on {as_of.isoformat()}")


def governing_version(versions: Sequence[WordingVersion], term_start: date) -> WordingVersion:
    """The wording version in force on the day the term started."""
    candidates = [v for v in versions if v.in_force_on(term_start)]
    if not candidates:
        raise NoWordingInForce(f"no wording version was in force on {term_start.isoformat()}")
    return max(candidates, key=lambda v: v.effective_from)


def endorsements_for_term(version: WordingVersion, term_start: date) -> list[Endorsement]:
    """Endorsements effective on or before the term start, in the order they apply."""
    applicable = [e for e in version.endorsements if e.effective_from <= term_start]
    return sorted(applicable, key=lambda e: (e.effective_from, e.endorsement_id))


def apply_endorsements(
    version: WordingVersion, endorsements: Sequence[Endorsement]
) -> tuple[ResolvedClause, ...]:
    """Apply endorsements to the base clause tree, keeping document order."""
    clauses = [
        ResolvedClause.from_clause(c, version=version.version, wording_id=version.wording_id)
        for c in version.clauses
    ]
    for endorsement in endorsements:
        clauses = _apply(clauses, endorsement, version)
    return tuple(clauses)


def _apply(
    clauses: list[ResolvedClause], endorsement: Endorsement, version: WordingVersion
) -> list[ResolvedClause]:
    new = [
        ResolvedClause.from_clause(
            c,
            version=version.version,
            wording_id=version.wording_id,
            endorsement_id=endorsement.endorsement_id,
        )
        for c in endorsement.clauses
    ]
    target = endorsement.target_clause_id
    if endorsement.operation == "add":
        return [*clauses, *new]
    if endorsement.operation == "replace":
        return [new[0] if c.clause_id == target else c for c in clauses]
    result: list[ResolvedClause] = []
    for clause in clauses:
        if clause.parent_id == target and clause.kind == "exception":
            continue
        result.append(clause)
        if clause.clause_id == target:
            result.extend(new)
    return result


def resolve_clauses(policy: Policy, versions: Sequence[WordingVersion], as_of: date) -> Resolution:
    """Resolve the clauses in force for ``policy`` on ``as_of``.

    ``versions`` are all stored versions of the policy's plan, each with its endorsements.
    """
    term, in_grace_gap = find_term(policy, as_of)
    version = governing_version(versions, term.start)
    endorsements = endorsements_for_term(version, term.start)
    clauses = apply_endorsements(version, endorsements)
    if in_grace_gap:
        _check_grace_length(policy, term, clauses, as_of)
    return Resolution(
        policy_id=policy.policy_id,
        as_of=as_of,
        term=term,
        in_grace_gap=in_grace_gap,
        wording_id=version.wording_id,
        insurer_code=version.insurer_code,
        plan_code=version.plan_code,
        version=version.version,
        endorsements_applied=tuple(e.endorsement_id for e in endorsements),
        clauses=clauses,
    )


def _check_grace_length(
    policy: Policy, term: PolicyTerm, clauses: Sequence[ResolvedClause], as_of: date
) -> None:
    """A renewal marked ``grace`` counts as one only if it came within the wording's grace
    period. A longer gap is a late renewal: no date in it is in force (AC-RES-06, AC-RES-07).

    When the governing wording has no grace-period clause, the gap is still reported as a
    grace gap and the engine declines the claim, citing the term's benefit clause.
    """
    grace = next((c.params for c in clauses if isinstance(c.params, GracePeriodParams)), None)
    if grace is None:
        return
    renewal = next(t for t in policy.terms if t.start > term.end)
    gap = (renewal.start - term.end).days - 1
    if gap > grace.days:
        raise NotInForce(
            f"policy {policy.policy_id} has no term in force on {as_of.isoformat()}: term "
            f"{renewal.term_no} began {gap} days after term {term.term_no} ended, beyond the "
            f"{grace.days}-day grace period"
        )
