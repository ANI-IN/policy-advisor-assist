"""The clause corpus as retrieval sees it, and the scope of one question.

A question's scope is what retrieval may cite for it: the insurer and plan, the wording
version that governs the date in question, the endorsements that apply, and the exact set of
clauses in force. The scope always comes from the section 1 resolver, so retrieval and the rules
engine agree on which clauses were in force.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from policy_advisor.domain.clauses import WordingDocument, WordingVersion
from policy_advisor.domain.decision import Citation, ResolvedClause
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve.resolver import (
    apply_endorsements,
    endorsements_for_term,
    governing_version,
    resolve_clauses,
)

#: A clause as it can be cited: (clause_id, wording_id, endorsement_id).
ClauseKey = tuple[str, str, str | None]


def key_of(citation: Citation | Mapping[str, Any]) -> ClauseKey:
    """The identity of a citable clause. ``version`` is implied by ``wording_id``."""
    if isinstance(citation, Citation):
        return (citation.clause_id, citation.wording_id, citation.endorsement_id)
    return (citation["clause_id"], citation["wording_id"], citation.get("endorsement_id"))


def version_from_document(document: WordingDocument) -> WordingVersion:
    return WordingVersion(
        wording_id=document.wording_id,
        insurer_code=document.insurer_code,
        insurer_name=document.insurer_name,
        plan_code=document.plan_code,
        plan_name=document.plan_name,
        version=document.version,
        effective_from=document.effective_from,
        effective_to=document.effective_to,
        content_hash="",
        clauses=document.clauses,
        endorsements=document.endorsements,
    )


@dataclass(frozen=True)
class Scope:
    """What retrieval may cite for one question."""

    insurer: str
    plan: str
    version: str
    wording_id: str
    as_of: date
    #: The date the governing version was chosen on: the term start for a policy question,
    #: ``as_of`` itself for a question about a plan.
    governed_from: date
    endorsements: tuple[str, ...]
    in_force: frozenset[ClauseKey]
    policy_id: str | None = None
    clauses: tuple[ResolvedClause, ...] = field(default=(), compare=False, repr=False)

    def allows(self, key: ClauseKey) -> bool:
        return key in self.in_force


@dataclass
class Corpus:
    """Wording versions by plan, and policies by id."""

    versions: dict[str, list[WordingVersion]]
    policies: dict[str, Policy] = field(default_factory=dict)

    @classmethod
    def from_versions(
        cls, versions: Iterable[WordingVersion], policies: Iterable[Policy] = ()
    ) -> Corpus:
        by_plan: dict[str, list[WordingVersion]] = {}
        for version in versions:
            by_plan.setdefault(version.plan_code, []).append(version)
        for plan_versions in by_plan.values():
            plan_versions.sort(key=lambda v: v.effective_from)
        return cls(by_plan, {p.policy_id: p for p in policies})

    @classmethod
    def load(cls, corpus_dir: Path) -> Corpus:
        """Read ``wordings/*.json`` and ``policies.json`` from the committed corpus."""
        documents = [
            WordingDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))
            for path in sorted((corpus_dir / "wordings").glob("*.json"))
        ]
        policies_path = corpus_dir / "policies.json"
        policies: list[Policy] = []
        if policies_path.exists():
            raw = json.loads(policies_path.read_text(encoding="utf-8"))
            policies = [Policy.model_validate(p) for p in raw["policies"]]
        return cls.from_versions((version_from_document(d) for d in documents), policies)

    def all_versions(self) -> list[WordingVersion]:
        return [v for plan in sorted(self.versions) for v in self.versions[plan]]

    def scope(
        self, *, as_of: date, policy_id: str | None = None, plan_code: str | None = None
    ) -> Scope:
        """Resolve the scope of a question about a policy, or about a plan on a date."""
        if policy_id is not None:
            policy = self.policies[policy_id]
            return scope_for_policy(policy, self.versions[policy.plan_code], as_of)
        if plan_code is None:
            raise ValueError("a question needs a policy_id or a plan_code")
        return scope_for_plan(self.versions[plan_code], as_of)

    def scope_for_question(self, question: Mapping[str, Any]) -> Scope:
        return self.scope(
            as_of=date.fromisoformat(question["as_of"]),
            policy_id=question.get("policy_id"),
            plan_code=question["plan_code"],
        )


def scope_for_policy(policy: Policy, versions: Sequence[WordingVersion], as_of: date) -> Scope:
    """The scope of a question about one policy on ``as_of`` (the admission date)."""
    resolution = resolve_clauses(policy, versions, as_of)
    return Scope(
        insurer=resolution.insurer_code,
        plan=resolution.plan_code,
        version=resolution.version,
        wording_id=resolution.wording_id,
        as_of=as_of,
        governed_from=resolution.term.start,
        endorsements=resolution.endorsements_applied,
        in_force=frozenset(key_of(c.citation) for c in resolution.clauses),
        policy_id=policy.policy_id,
        clauses=resolution.clauses,
    )


def scope_for_plan(versions: Sequence[WordingVersion], as_of: date) -> Scope:
    """The scope of a question about a plan as it stands on ``as_of``.

    Uses the resolver's own steps with ``as_of`` in place of a term start: the version in
    force on that day and the endorsements effective by then.
    """
    version = governing_version(versions, as_of)
    endorsements = endorsements_for_term(version, as_of)
    clauses = apply_endorsements(version, endorsements)
    return Scope(
        insurer=version.insurer_code,
        plan=version.plan_code,
        version=version.version,
        wording_id=version.wording_id,
        as_of=as_of,
        governed_from=as_of,
        endorsements=tuple(e.endorsement_id for e in endorsements),
        in_force=frozenset(key_of(c.citation) for c in clauses),
        clauses=clauses,
    )


def load_questions(corpus_dir: Path, name: str) -> list[dict[str, Any]]:
    """One question set: ``gold``, ``holdout`` or ``version``."""
    path = corpus_dir / "questions" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))["questions"]
