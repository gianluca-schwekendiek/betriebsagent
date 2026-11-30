"""privacy: retention and erasure; workflows: cases that are being deleted

Revision ID: 0005_privacy
Revises: 0004_workflows
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_privacy"
down_revision: str | Sequence[str] | None = "0004_workflows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "privacy"
STATUSES = "'new', 'waiting', 'unclear', 'completed', 'needs_human'"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def _counter(name: str) -> sa.Column[int]:
    return sa.Column(name, sa.Integer(), server_default=sa.text("0"), nullable=False)


def _replace_status_check(statuses: str) -> None:
    name = op.f("ck_cases_status")
    op.drop_constraint(name, "cases", schema="workflows", type_="check")
    op.create_check_constraint(name, "cases", f"status IN ({statuses})", schema="workflows")


def upgrade() -> None:
    _replace_status_check(f"{STATUSES}, 'deleting'")

    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS privacy"))
    rules = op.create_table(
        "retention_rules",
        sa.Column("data_type", sa.String(length=32), nullable=False),
        sa.Column("days", sa.Integer(), nullable=True),
        sa.Column("updated_at", _ts(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("days >= 1", name=op.f("ck_retention_rules_days")),
        sa.PrimaryKeyConstraint("data_type", name=op.f("pk_retention_rules")),
        schema=SCHEMA,
    )
    op.create_table(
        "retention_runs",
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("finished_at", _ts(), nullable=True),
        _counter("deleted_cases"),
        _counter("blocked_cases"),
        _counter("deleted_sessions"),
        sa.PrimaryKeyConstraint("run_date", name=op.f("pk_retention_runs")),
        schema=SCHEMA,
    )
    op.create_table(
        "erasure_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=True),
        sa.Column("requested_at", _ts(), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", _ts(), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'deleting_account', 'done')", name=op.f("ck_erasure_jobs_status")
        ),
        sa.CheckConstraint(
            "(status = 'done') = (user_id IS NULL)", name=op.f("ck_erasure_jobs_user")
        ),
        sa.CheckConstraint(
            "(status = 'done') = (finished_at IS NOT NULL)",
            name=op.f("ck_erasure_jobs_finished"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_erasure_jobs")),
        sa.UniqueConstraint("user_id", name=op.f("uq_erasure_jobs_user_id")),
        schema=SCHEMA,
    )
    # No period yet: closed cases are only deleted after somebody sets one.
    op.bulk_insert(rules, [{"data_type": "cases", "days": None}])


def downgrade() -> None:
    op.drop_table("erasure_jobs", schema=SCHEMA)
    op.drop_table("retention_runs", schema=SCHEMA)
    op.drop_table("retention_rules", schema=SCHEMA)
    op.execute(sa.text("DROP SCHEMA IF EXISTS privacy"))
    # Cases that are being deleted have no content any more.
    op.execute(sa.text("DELETE FROM workflows.cases WHERE status = 'deleting'"))
    _replace_status_check(STATUSES)
