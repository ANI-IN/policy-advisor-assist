"""Repositories over the clause store, policies, audit records and idempotency keys.

Demo mutable-store (section 1). Kept as the evidence for ADR 0001; not part of the service.

This store applies an endorsement by editing the stored clause rows in place, the first
option ADR 0001 rejects. The endorsement row is kept only so a repeated ingest is still a
no-op. Once a clause is edited, its earlier text and parameters are gone, so a decision
recorded before the edit can no longer be reproduced or explained.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from policy_advisor.domain.audit import AuditRecord
from policy_advisor.domain.clauses import Clause, Endorsement, WordingDocument, WordingVersion
from policy_advisor.domain.errors import (
    EndorsementConflict,
    InvalidEndorsement,
    VersionOutOfOrder,
    WordingConflict,
)
from policy_advisor.domain.policy import Policy, PolicyTerm, PriorCover
from policy_advisor.store.tables import (
    AuditRow,
    ClauseRow,
    EndorsementRow,
    IdempotencyRow,
    PolicyRow,
    PolicyTermRow,
    PriorCoverRow,
    WordingRow,
)


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_hash(model: BaseModel, *, exclude: set[str] | None = None) -> str:
    """SHA-256 of the model's canonical JSON form."""
    data = model.model_dump(mode="json", by_alias=True, exclude=exclude)
    return hashlib.sha256(canonical_json(data).encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class IngestResult:
    wording_id: str
    content_hash: str
    created: bool
    endorsements_created: tuple[str, ...]
    endorsements_unchanged: tuple[str, ...]

    @property
    def changed(self) -> bool:
        return self.created or bool(self.endorsements_created)


class WordingRepository:
    """Append-only store of wording versions and their endorsements (ADR 0001)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def ingest(self, document: WordingDocument) -> IngestResult:
        """Store a wording version and any endorsements that are not stored yet.

        Identical content is a no-op (INV-4). A different document under an existing
        wording id or endorsement id is a conflict, because stored versions never change.
        """
        wording_id = document.wording_id
        digest = content_hash(document, exclude={"endorsements"})
        existing = self.session.get(WordingRow, wording_id)
        if existing is not None:
            if existing.content_hash != digest:
                raise WordingConflict(
                    f"{wording_id} is already stored with different content; "
                    "publish a new version instead"
                )
            created = False
        else:
            self._check_order(document)
            self._insert_wording(document, digest)
            created = True

        clause_kinds = {c.clause_id: c.kind for c in self._clauses(wording_id)}
        added_by_endorsement = {
            row.target_clause_id
            for row in self._endorsement_rows(wording_id)
            if row.operation == "add"
        }
        new: list[str] = []
        unchanged: list[str] = []
        for endorsement in document.endorsements:
            row = self.session.get(EndorsementRow, endorsement.endorsement_id)
            e_hash = content_hash(endorsement)
            if row is not None:
                if row.content_hash != e_hash or row.wording_id != wording_id:
                    raise EndorsementConflict(
                        f"{endorsement.endorsement_id} is already stored with different content"
                    )
                unchanged.append(endorsement.endorsement_id)
                continue
            _check_endorsement(endorsement, document, clause_kinds, added_by_endorsement)
            if endorsement.operation == "add":
                added_by_endorsement.add(endorsement.target_clause_id)
            self.session.add(
                EndorsementRow(
                    endorsement_id=endorsement.endorsement_id,
                    wording_id=wording_id,
                    effective_from=endorsement.effective_from,
                    operation=endorsement.operation,
                    target_clause_id=endorsement.target_clause_id,
                    title=endorsement.title,
                    text=endorsement.text,
                    clauses=[c.model_dump(mode="json") for c in endorsement.clauses],
                    content_hash=e_hash,
                    created_at=_now(),
                )
            )
            new.append(endorsement.endorsement_id)
            self.session.flush()
            self._apply_in_place(wording_id, endorsement)
        self.session.flush()
        return IngestResult(wording_id, digest, created, tuple(new), tuple(unchanged))

    def _apply_in_place(self, wording_id: str, endorsement: Endorsement) -> None:
        """Rewrite the stored clauses so they read as amended. The old text is not kept."""
        rows = list(
            self.session.scalars(select(ClauseRow).where(ClauseRow.wording_id == wording_id))
        )
        target = endorsement.target_clause_id
        if endorsement.operation == "replace":
            row = next(r for r in rows if r.clause_id == target)
            amended = endorsement.clauses[0]
            row.title = amended.title
            row.text = amended.text
            row.params = amended.params.model_dump(mode="json")
            return
        if endorsement.operation == "replace_exception":
            for row in rows:
                if row.parent_id == target and row.kind == "exception":
                    self.session.delete(row)
            self.session.flush()
        position = max(r.position for r in rows) + 1
        for offset, clause in enumerate(endorsement.clauses):
            self.session.add(
                ClauseRow(
                    wording_id=wording_id,
                    position=position + offset,
                    clause_id=clause.clause_id,
                    parent_id=clause.parent_id,
                    kind=clause.kind,
                    title=clause.title,
                    text=clause.text,
                    params=clause.params.model_dump(mode="json"),
                )
            )
        self.session.flush()

    def _check_order(self, document: WordingDocument) -> None:
        latest = self.session.scalars(
            select(WordingRow)
            .where(WordingRow.plan_code == document.plan_code)
            .order_by(WordingRow.effective_from.desc())
            .limit(1)
        ).first()
        if latest is not None and document.effective_from <= latest.effective_from:
            raise VersionOutOfOrder(
                f"{document.wording_id} must take effect after {latest.wording_id} "
                f"({latest.effective_from.isoformat()})"
            )

    def _insert_wording(self, document: WordingDocument, digest: str) -> None:
        self.session.add(
            WordingRow(
                wording_id=document.wording_id,
                insurer_code=document.insurer_code,
                insurer_name=document.insurer_name,
                plan_code=document.plan_code,
                plan_name=document.plan_name,
                version=document.version,
                effective_from=document.effective_from,
                effective_to=document.effective_to,
                content_hash=digest,
                customer_information_sheet=[
                    row.model_dump(mode="json") for row in document.customer_information_sheet
                ],
                synthetic_notice=document.synthetic_notice,
                created_at=_now(),
            )
        )
        self.session.flush()
        for position, clause in enumerate(document.clauses):
            self.session.add(
                ClauseRow(
                    wording_id=document.wording_id,
                    position=position,
                    clause_id=clause.clause_id,
                    parent_id=clause.parent_id,
                    kind=clause.kind,
                    title=clause.title,
                    text=clause.text,
                    params=clause.params.model_dump(mode="json"),
                )
            )
        self.session.flush()

    def _clauses(self, wording_id: str) -> list[Clause]:
        rows = self.session.scalars(
            select(ClauseRow).where(ClauseRow.wording_id == wording_id).order_by(ClauseRow.position)
        )
        return [
            Clause(
                clause_id=r.clause_id,
                parent_id=r.parent_id,
                kind=r.kind,  # type: ignore[arg-type]
                title=r.title,
                text=r.text,
                params=r.params,  # type: ignore[arg-type]
            )
            for r in rows
        ]

    def _endorsement_rows(self, wording_id: str) -> list[EndorsementRow]:
        return list(
            self.session.scalars(
                select(EndorsementRow)
                .where(EndorsementRow.wording_id == wording_id)
                .order_by(EndorsementRow.effective_from, EndorsementRow.endorsement_id)
            )
        )

    def _version(self, row: WordingRow) -> WordingVersion:
        return WordingVersion(
            wording_id=row.wording_id,
            insurer_code=row.insurer_code,
            insurer_name=row.insurer_name,
            plan_code=row.plan_code,
            plan_name=row.plan_name,
            version=row.version,
            effective_from=row.effective_from,
            effective_to=row.effective_to,
            content_hash=row.content_hash,
            clauses=tuple(self._clauses(row.wording_id)),
            # The clauses already read as amended, so no endorsement is handed on.
            endorsements=(),
        )

    def versions(self, plan_code: str) -> list[WordingVersion]:
        """Every stored version of a plan, oldest first, each with its endorsements."""
        rows = self.session.scalars(
            select(WordingRow)
            .where(WordingRow.plan_code == plan_code)
            .order_by(WordingRow.effective_from)
        )
        return [self._version(row) for row in rows]

    def all_versions(self) -> list[WordingVersion]:
        """Every stored version of every plan, for indexing and seeding checks."""
        rows = self.session.scalars(
            select(WordingRow).order_by(WordingRow.plan_code, WordingRow.effective_from)
        )
        return [self._version(row) for row in rows]


def _check_endorsement(
    endorsement: Endorsement,
    document: WordingDocument,
    clause_kinds: dict[str, str],
    added_by_endorsement: set[str],
) -> None:
    target = endorsement.target_clause_id
    if endorsement.effective_from < document.effective_from:
        raise InvalidEndorsement(
            f"{endorsement.endorsement_id} takes effect before {document.wording_id} does"
        )
    if not target.startswith(document.plan_code + "-"):
        raise InvalidEndorsement(f"{target} is not a clause of {document.plan_code}")
    if endorsement.operation == "add":
        if target in clause_kinds or target in added_by_endorsement:
            raise InvalidEndorsement(f"{target} already exists in {document.wording_id}")
        parent = endorsement.clauses[0].parent_id
        if parent is not None and parent not in clause_kinds:
            raise InvalidEndorsement(f"{target} has unknown parent {parent}")
        return
    kind = clause_kinds.get(target)
    if kind is None:
        raise InvalidEndorsement(f"{target} does not exist in {document.wording_id}")
    if endorsement.operation == "replace" and endorsement.clauses[0].kind != kind:
        raise InvalidEndorsement(f"replace keeps the clause kind; {target} is a {kind}")
    if endorsement.operation == "replace_exception" and kind not in ("exclusion", "waiting_period"):
        raise InvalidEndorsement(f"replace_exception targets an exclusion; {target} is a {kind}")


class PolicyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, policy: Policy) -> None:
        self.session.add(
            PolicyRow(
                policy_id=policy.policy_id,
                customer_id=policy.customer_id,
                insurer_code=policy.insurer_code,
                plan_code=policy.plan_code,
                first_inception=policy.first_inception,
                issue_date=policy.issue_date,
                declared_conditions=list(policy.declared_conditions),
            )
        )
        self.session.flush()
        for term in policy.terms:
            self.session.add(
                PolicyTermRow(
                    policy_id=policy.policy_id,
                    term_no=term.term_no,
                    start_date=term.start,
                    end_date=term.end,
                    sum_insured=term.sum_insured,
                    renewal=term.renewal,
                    premium_mode=term.premium_mode,
                )
            )
        for seq, prior in enumerate(policy.prior_cover, start=1):
            self.session.add(
                PriorCoverRow(
                    policy_id=policy.policy_id,
                    seq=seq,
                    source=prior.source,
                    insurer_code=prior.insurer_code,
                    plan_code=prior.plan_code,
                    policy_ref=prior.policy_ref,
                    start_date=prior.start,
                    end_date=prior.end,
                    sum_insured=prior.sum_insured,
                )
            )
        self.session.flush()

    def get(self, policy_id: str) -> Policy | None:
        row = self.session.get(PolicyRow, policy_id)
        if row is None:
            return None
        terms = self.session.scalars(
            select(PolicyTermRow)
            .where(PolicyTermRow.policy_id == policy_id)
            .order_by(PolicyTermRow.term_no)
        )
        priors = self.session.scalars(
            select(PriorCoverRow)
            .where(PriorCoverRow.policy_id == policy_id)
            .order_by(PriorCoverRow.seq)
        )
        return Policy(
            policy_id=row.policy_id,
            customer_id=row.customer_id,
            insurer_code=row.insurer_code,
            plan_code=row.plan_code,
            first_inception=row.first_inception,
            issue_date=row.issue_date,
            declared_conditions=tuple(row.declared_conditions),
            terms=tuple(
                PolicyTerm(
                    term_no=t.term_no,
                    start=t.start_date,
                    end=t.end_date,
                    sum_insured=t.sum_insured,
                    renewal=t.renewal,  # type: ignore[arg-type]
                    premium_mode=t.premium_mode,  # type: ignore[arg-type]
                )
                for t in terms
            ),
            prior_cover=tuple(
                PriorCover(
                    source=p.source,  # type: ignore[arg-type]
                    insurer_code=p.insurer_code,
                    plan_code=p.plan_code,
                    policy_ref=p.policy_ref,
                    start=p.start_date,
                    end=p.end_date,
                    sum_insured=p.sum_insured,
                )
                for p in priors
            ),
        )


class AuditRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, record: dict[str, Any]) -> None:
        """Store a validated, already redacted audit record (see ``AuditRecord``)."""
        self.session.add(
            AuditRow(
                decision_id=record["decision_id"],
                recorded_at=datetime.fromisoformat(record["recorded_at"]),
                policy_id=record["decision"]["policy_id"],
                outcome=record["decision"]["outcome"],
                record=record,
            )
        )
        self.session.flush()

    def get(self, decision_id: str) -> AuditRecord | None:
        row = self.session.get(AuditRow, decision_id)
        return None if row is None else AuditRecord.model_validate(row.record)


@dataclass(frozen=True)
class StoredResponse:
    request_hash: str
    status_code: int
    media_type: str
    body: str


class IdempotencyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, scope_hash: str) -> StoredResponse | None:
        row = self.session.get(IdempotencyRow, scope_hash)
        if row is None:
            return None
        return StoredResponse(row.request_hash, row.status_code, row.media_type, row.body)

    def put(
        self,
        scope_hash: str,
        *,
        caller_id: str,
        method: str,
        path: str,
        response: StoredResponse,
    ) -> None:
        self.session.add(
            IdempotencyRow(
                scope_hash=scope_hash,
                caller_id=caller_id,
                method=method,
                path=path,
                request_hash=response.request_hash,
                status_code=response.status_code,
                media_type=response.media_type,
                body=response.body,
                created_at=_now(),
            )
        )
        self.session.flush()
