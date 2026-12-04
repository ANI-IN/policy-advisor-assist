"""As-of resolution, built from the unreviewed plan in specs/drill/flawed-plan.md.

Demo flawed-plan (section 1). Kept to show what the plan produces; not part of the service.

1. Find the policy term that contains the date.
2. Use the wording version with the latest effective date: the current wording.
3. Apply every stored endorsement, sorted by effective date.
4. Endorsements override base clauses: ``replace_exception`` replaces the target clause and
   everything under it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from policy_advisor.domain.clauses import Endorsement, WordingVersion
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
    """The current wording: the version with the latest effective date."""
    if not versions:
        raise NoWordingInForce(f"no wording version is stored (term start {term_start})")
    return max(versions, key=lambda v: v.effective_from)


def endorsements_for_term(version: WordingVersion, term_start: date) -> list[Endorsement]:
    """Every endorsement on the version, in the order the insurer published them."""
    return sorted(version.endorsements, key=lambda e: e.effective_from)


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
        if clause.clause_id == target:
            result.extend(new)
        elif clause.parent_id != target:
            result.append(clause)
    return result


def resolve_clauses(policy: Policy, versions: Sequence[WordingVersion], as_of: date) -> Resolution:
    """Resolve the clauses in force for ``policy`` on ``as_of``.

    ``versions`` are all stored versions of the policy's plan, each with its endorsements.
    """
    term, in_grace_gap = find_term(policy, as_of)
    version = governing_version(versions, term.start)
    endorsements = endorsements_for_term(version, term.start)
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
        clauses=apply_endorsements(version, endorsements),
    )
