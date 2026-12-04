"""Use cases behind the routes: resolve, evaluate with an audit record, replay.

Routes stay thin; this module wires the store, the resolver and the rules engine together
and owns the transaction for each write.
"""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, date, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from policy_advisor.api.extensions import Registry
from policy_advisor.domain.audit import AuditRecord, ClauseUse, ReplayResult, ResolutionSummary
from policy_advisor.domain.claim import (
    DESCRIPTION_MAX_LENGTH,
    FREE_TEXT_LINE_FIELDS,
    PERSONAL_FIELDS,
    Claim,
)
from policy_advisor.domain.decision import Decision, Resolution
from policy_advisor.domain.errors import AuditNotReplayable, DecisionNotFound, PolicyNotFound
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve.resolver import resolve_clauses
from policy_advisor.rules.engine import evaluate
from policy_advisor.store.repository import (
    AuditRepository,
    PolicyRepository,
    WordingRepository,
    content_hash,
)


class CoverageService:
    def __init__(self, session: Session, registry: Registry) -> None:
        self.session = session
        self.registry = registry
        self.policies = PolicyRepository(session)
        self.wordings = WordingRepository(session)
        self.audit = AuditRepository(session)

    def policy(self, policy_id: str) -> Policy:
        policy = self.policies.get(policy_id)
        if policy is None:
            raise PolicyNotFound(f"policy {policy_id} does not exist")
        return policy

    def resolve(self, policy: Policy, as_of: date) -> Resolution:
        return resolve_clauses(policy, self.wordings.versions(policy.plan_code), as_of)

    def decide(self, claim: Claim) -> tuple[Decision, Resolution]:
        policy = self.policy(claim.policy_id)
        resolution = self.resolve(policy, claim.admission_date)
        return evaluate(claim, policy, resolution), resolution

    def evaluate_and_record(
        self,
        claim: Claim,
        caller_id: str,
        *,
        decision_id: str | None = None,
        recorded_at: datetime | None = None,
    ) -> tuple[str, Decision]:
        """Decide the claim and store its audit record in one transaction.

        ``decision_id`` and ``recorded_at`` default to a new UUID and now; the seed command
        passes fixed values for the replay demo.
        """
        with self.session.begin():
            decision, resolution = self.decide(claim)
            record = AuditRecord(
                decision_id=decision_id or str(uuid.uuid4()),
                recorded_at=recorded_at or datetime.now(UTC),
                caller_id=caller_id,
                claim=claim.model_dump(mode="json", exclude=set(PERSONAL_FIELDS)),
                resolution=ResolutionSummary(
                    wording_id=resolution.wording_id,
                    version=resolution.version,
                    term_no=resolution.term.term_no,
                    term_start=resolution.term.start,
                    in_grace_gap=resolution.in_grace_gap,
                    endorsements_applied=resolution.endorsements_applied,
                ),
                clauses=tuple(
                    ClauseUse(citation=c.citation, content_hash=content_hash(c))
                    for c in resolution.clauses
                ),
                decision=decision,
            )
            data = record.model_dump(mode="json")
            stored = keep_engine_inputs(data, self.registry.redact_audit(copy.deepcopy(data)))
            AuditRecord.model_validate(stored)
            self.audit.add(stored)
        return record.decision_id, decision

    def audit_record(self, decision_id: str) -> AuditRecord:
        record = self.audit.get(decision_id)
        if record is None:
            raise DecisionNotFound(f"decision {decision_id} does not exist")
        return record

    def replay(self, decision_id: str) -> ReplayResult:
        """Re-run a recorded decision against the store as it is now and compare."""
        record = self.audit_record(decision_id)
        replayed, resolution = self.decide(replay_claim(decision_id, record.claim))
        original = record.decision
        differences = tuple(
            name
            for name in Decision.model_fields
            if getattr(original, name) != getattr(replayed, name)
        )
        now = {
            (c.clause_id, c.version, c.endorsement_id): content_hash(c) for c in resolution.clauses
        }
        then = {
            (u.citation.clause_id, u.citation.version, u.citation.endorsement_id): u
            for u in record.clauses
        }
        changed = [use.citation for key, use in then.items() if now.get(key) != use.content_hash]
        changed += [
            c.citation
            for c in resolution.clauses
            if (c.clause_id, c.version, c.endorsement_id) not in then
        ]
        return ReplayResult(
            decision_id=decision_id,
            matches=not differences,
            original_outcome=original.outcome,
            replayed_outcome=replayed.outcome,
            original_payable=original.payable,
            replayed_payable=replayed.payable,
            differences=differences,
            changed_clauses=tuple(changed),
        )


#: Parts of an audit record that are engine inputs or fingerprints, never free text.
_STRUCTURAL_KEYS = ("decision_id", "recorded_at", "resolution", "clauses")


def keep_engine_inputs(original: dict[str, Any], redacted: dict[str, Any]) -> dict[str, Any]:
    """The redacted audit record with every engine input restored from ``original``.

    Audit redactors receive the whole record (``registry.audit_redactors``), but only free text may
    change: the line-item descriptions, the reason messages and the trace. The claim's engine
    inputs, the decision id, the resolution and the clause fingerprints are taken from the
    original, so a redactor can never change what a replay decides.
    """
    result = dict(redacted)
    for key in _STRUCTURAL_KEYS:
        result[key] = original[key]
    claim = dict(original["claim"])
    redacted_lines = redacted.get("claim", {}).get("line_items", [])
    lines = []
    for index, item in enumerate(original["claim"]["line_items"]):
        changed = redacted_lines[index] if index < len(redacted_lines) else item
        lines.append(
            {
                **item,
                **{k: changed[k] for k in FREE_TEXT_LINE_FIELDS if k in changed},
            }
        )
    claim["line_items"] = lines
    result["claim"] = claim
    return result


def replay_claim(decision_id: str, stored: dict[str, Any]) -> Claim:
    """The claim to re-run from a stored audit record.

    Redaction may have lengthened a line-item description past its limit (a placeholder is
    longer than what it replaced). Descriptions are display text the engine never reads, so
    they are shortened to fit. Anything else that no longer validates means the record cannot
    be replayed: ``AuditNotReplayable`` (422 ``audit-not-replayable``), not a 500.
    """
    data = dict(stored)
    lines = data.get("line_items")
    if isinstance(lines, list):
        data["line_items"] = [
            {**item, "description": item["description"][:DESCRIPTION_MAX_LENGTH]}
            if isinstance(item, dict) and isinstance(item.get("description"), str)
            else item
            for item in lines
        ]
    try:
        return Claim.model_validate(data)
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in error.errors()})
        raise AuditNotReplayable(
            f"decision {decision_id} cannot be replayed: the stored claim no longer validates "
            f"({', '.join(fields)})"
        ) from error
