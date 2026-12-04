"""Initial schema: wordings, clauses, endorsements, policies, audit records, idempotency keys.

Revision ID: 0001
Revises:
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_records",
        sa.Column("decision_id", sa.String(length=36), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_id", sa.String(length=16), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("record", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("decision_id"),
    )
    op.create_index("ix_audit_records_policy_id", "audit_records", ["policy_id"])
    op.create_table(
        "idempotency_keys",
        sa.Column("scope_hash", sa.String(length=64), nullable=False),
        sa.Column("caller_id", sa.String(length=64), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=300), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("scope_hash"),
    )
    op.create_table(
        "policies",
        sa.Column("policy_id", sa.String(length=16), nullable=False),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("insurer_code", sa.String(length=8), nullable=False),
        sa.Column("plan_code", sa.String(length=16), nullable=False),
        sa.Column("first_inception", sa.Date(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("declared_conditions", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("policy_id"),
    )
    op.create_index("ix_policies_customer_id", "policies", ["customer_id"])
    op.create_table(
        "wordings",
        sa.Column("wording_id", sa.String(length=40), nullable=False),
        sa.Column("insurer_code", sa.String(length=8), nullable=False),
        sa.Column("insurer_name", sa.String(length=120), nullable=False),
        sa.Column("plan_code", sa.String(length=16), nullable=False),
        sa.Column("plan_name", sa.String(length=120), nullable=False),
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("customer_information_sheet", sa.JSON(), nullable=False),
        sa.Column("synthetic_notice", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("wording_id"),
        sa.UniqueConstraint("plan_code", "version", name="uq_wordings_plan_version"),
    )
    op.create_index("ix_wordings_plan_code", "wordings", ["plan_code"])
    op.create_table(
        "clauses",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("wording_id", sa.String(length=40), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("clause_id", sa.String(length=40), nullable=False),
        sa.Column("parent_id", sa.String(length=40), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["wording_id"],
            ["wordings.wording_id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("wording_id", "clause_id", name="uq_clauses_wording_clause"),
    )
    op.create_index("ix_clauses_wording_id", "clauses", ["wording_id"])
    op.create_table(
        "endorsements",
        sa.Column("endorsement_id", sa.String(length=40), nullable=False),
        sa.Column("wording_id", sa.String(length=40), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("operation", sa.String(length=20), nullable=False),
        sa.Column("target_clause_id", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("clauses", sa.JSON(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["wording_id"],
            ["wordings.wording_id"],
        ),
        sa.PrimaryKeyConstraint("endorsement_id"),
    )
    op.create_index("ix_endorsements_wording_id", "endorsements", ["wording_id"])
    op.create_table(
        "policy_terms",
        sa.Column("policy_id", sa.String(length=16), nullable=False),
        sa.Column("term_no", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("sum_insured", sa.BigInteger(), nullable=False),
        sa.Column("renewal", sa.String(length=10), nullable=False),
        sa.Column("premium_mode", sa.String(length=12), nullable=False),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["policies.policy_id"],
        ),
        sa.PrimaryKeyConstraint("policy_id", "term_no"),
    )
    op.create_table(
        "prior_covers",
        sa.Column("policy_id", sa.String(length=16), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=12), nullable=False),
        sa.Column("insurer_code", sa.String(length=8), nullable=False),
        sa.Column("plan_code", sa.String(length=16), nullable=False),
        sa.Column("policy_ref", sa.String(length=32), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("sum_insured", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["policies.policy_id"],
        ),
        sa.PrimaryKeyConstraint("policy_id", "seq"),
    )


def downgrade() -> None:
    op.drop_table("prior_covers")
    op.drop_table("policy_terms")
    op.drop_index("ix_endorsements_wording_id", table_name="endorsements")
    op.drop_table("endorsements")
    op.drop_index("ix_clauses_wording_id", table_name="clauses")
    op.drop_table("clauses")
    op.drop_index("ix_wordings_plan_code", table_name="wordings")
    op.drop_table("wordings")
    op.drop_index("ix_policies_customer_id", table_name="policies")
    op.drop_table("policies")
    op.drop_table("idempotency_keys")
    op.drop_index("ix_audit_records_policy_id", table_name="audit_records")
    op.drop_table("audit_records")
