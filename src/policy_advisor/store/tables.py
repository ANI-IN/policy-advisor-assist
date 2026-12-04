"""SQLAlchemy tables. The same models run on SQLite and on Postgres 16.

Wordings, clauses and endorsements are append-only (ADR 0001): rows are inserted, never
updated, so an old decision can always be replayed against the clauses it used.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class WordingRow(Base):
    __tablename__ = "wordings"
    __table_args__ = (UniqueConstraint("plan_code", "version", name="uq_wordings_plan_version"),)

    wording_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    insurer_code: Mapped[str] = mapped_column(String(8))
    insurer_name: Mapped[str] = mapped_column(String(120))
    plan_code: Mapped[str] = mapped_column(String(16), index=True)
    plan_name: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(16))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    customer_information_sheet: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    synthetic_notice: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClauseRow(Base):
    __tablename__ = "clauses"
    __table_args__ = (
        UniqueConstraint("wording_id", "clause_id", name="uq_clauses_wording_clause"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    wording_id: Mapped[str] = mapped_column(ForeignKey("wordings.wording_id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    clause_id: Mapped[str] = mapped_column(String(40))
    parent_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    params: Mapped[dict[str, Any]] = mapped_column(JSON)


class EndorsementRow(Base):
    __tablename__ = "endorsements"

    endorsement_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    wording_id: Mapped[str] = mapped_column(ForeignKey("wordings.wording_id"), index=True)
    effective_from: Mapped[date] = mapped_column(Date)
    operation: Mapped[str] = mapped_column(String(20))
    target_clause_id: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    clauses: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PolicyRow(Base):
    __tablename__ = "policies"

    policy_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(16), index=True)
    insurer_code: Mapped[str] = mapped_column(String(8))
    plan_code: Mapped[str] = mapped_column(String(16))
    first_inception: Mapped[date] = mapped_column(Date)
    issue_date: Mapped[date] = mapped_column(Date)
    declared_conditions: Mapped[list[str]] = mapped_column(JSON)


class PolicyTermRow(Base):
    __tablename__ = "policy_terms"

    policy_id: Mapped[str] = mapped_column(ForeignKey("policies.policy_id"), primary_key=True)
    term_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    sum_insured: Mapped[int] = mapped_column(BigInteger)
    renewal: Mapped[str] = mapped_column(String(10))
    premium_mode: Mapped[str] = mapped_column(String(12))


class PriorCoverRow(Base):
    __tablename__ = "prior_covers"

    policy_id: Mapped[str] = mapped_column(ForeignKey("policies.policy_id"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(12))
    insurer_code: Mapped[str] = mapped_column(String(8))
    plan_code: Mapped[str] = mapped_column(String(16))
    policy_ref: Mapped[str] = mapped_column(String(32))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    sum_insured: Mapped[int] = mapped_column(BigInteger)


class AuditRow(Base):
    __tablename__ = "audit_records"

    decision_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    policy_id: Mapped[str] = mapped_column(String(16), index=True)
    outcome: Mapped[str] = mapped_column(String(32))
    record: Mapped[dict[str, Any]] = mapped_column(JSON)


class IdempotencyRow(Base):
    """One ``Idempotency-Key`` per caller, method and path (``scope_hash`` is the primary key).

    A request first inserts a ``pending`` row; the primary key makes that insert the lock, so
    only one request with a key runs. A 2xx response completes the row; any other outcome
    deletes it.
    """

    __tablename__ = "idempotency_keys"

    scope_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[str] = mapped_column(String(10), default="complete", server_default="complete")
    caller_id: Mapped[str] = mapped_column(String(64))
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(300))
    request_hash: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(100))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
