"""approvals: proposals, decisions and their single execution

Revision ID: 0003_approvals
Revises: 0002_audit
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_approvals"
down_revision: str | Sequence[str] | None = "0002_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "approvals"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS approvals"))
    op.create_table(
        "approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("run_no", sa.Integer(), nullable=False),
        sa.Column("area", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("action_version", sa.Integer(), nullable=False),
        sa.Column("system", sa.String(length=64), nullable=False),
        sa.Column("proposed_args", postgresql.JSONB(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", _ts(), nullable=False),
        sa.Column("expires_at", _ts(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("approved_args", postgresql.JSONB(), nullable=True),
        sa.Column("approved_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("execute_until", _ts(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", _ts(), nullable=True),
        sa.Column("settled_at", _ts(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')",
            name=op.f("ck_approvals_status"),
        ),
        sa.CheckConstraint(
            "(status = 'approved') = (approved_args IS NOT NULL)"
            " AND (status = 'approved') = (approved_fingerprint IS NOT NULL)"
            " AND (status = 'approved') = (execute_until IS NOT NULL)",
            name=op.f("ck_approvals_approved_values"),
        ),
        sa.CheckConstraint(
            "(status IN ('approved', 'rejected')) = (decided_by IS NOT NULL)"
            " AND (decided_by IS NULL) = (decided_at IS NULL)",
            name=op.f("ck_approvals_decision"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approvals")),
        sa.UniqueConstraint("case_id", "run_no", name=op.f("uq_approvals_case_id")),
        schema=SCHEMA,
    )
    for column in ("area", "requested_by", "decided_by"):
        op.create_index(op.f(f"ix_approvals_{column}"), "approvals", [column], schema=SCHEMA)

    op.create_table(
        "executions",
        sa.Column("approval_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", _ts(), nullable=False),
        sa.Column("deadline_at", _ts(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("outcome_code", sa.String(length=64), nullable=True),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("finished_at", _ts(), nullable=True),
        sa.Column("resolution", sa.String(length=16), nullable=True),
        sa.Column("resolution_reason", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", _ts(), nullable=True),
        sa.Column("late_outcome", sa.String(length=16), nullable=True),
        sa.Column("late_external_id", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('executed', 'not_executed', 'unknown')",
            name=op.f("ck_executions_outcome"),
        ),
        sa.CheckConstraint(
            "(outcome IS NULL) = (outcome_code IS NULL)"
            " AND (outcome IS NULL) = (finished_at IS NULL)",
            name=op.f("ck_executions_finished"),
        ),
        sa.CheckConstraint(
            "resolution IN ('executed', 'not_executed')", name=op.f("ck_executions_resolution")
        ),
        sa.CheckConstraint(
            "(resolution IS NULL) = (resolved_by IS NULL)"
            " AND (resolution IS NULL) = (resolved_at IS NULL)"
            " AND (resolution IS NULL) = (resolution_reason IS NULL)",
            name=op.f("ck_executions_resolved"),
        ),
        sa.CheckConstraint(
            "resolution IS NULL OR outcome = 'unknown'",
            name=op.f("ck_executions_only_unknown_resolved"),
        ),
        sa.ForeignKeyConstraint(
            ["approval_id"],
            ["approvals.approvals.id"],
            name=op.f("fk_executions_approval_id_approvals"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("approval_id", name=op.f("pk_executions")),
        sa.UniqueConstraint("attempt_id", name=op.f("uq_executions_attempt_id")),
        schema=SCHEMA,
    )
    op.create_index(op.f("ix_executions_resolved_by"), "executions", ["resolved_by"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_table("executions", schema=SCHEMA)
    op.drop_table("approvals", schema=SCHEMA)
    op.execute(sa.text("DROP SCHEMA IF EXISTS approvals"))
