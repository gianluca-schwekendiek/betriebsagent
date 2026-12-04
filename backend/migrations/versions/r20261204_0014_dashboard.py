"""knowledge and connectors: report of each sync run and status of each pipeline (milestone 8)

Revision ID: 0014_dashboard
Revises: 0013_phone
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_dashboard"
down_revision: str | Sequence[str] | None = "0013_phone"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KNOWLEDGE = "knowledge"
CONNECTORS = "connectors"
_REPORT = ("last_updated", "last_deleted", "last_failed")


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    for column in _REPORT:
        op.add_column(
            "sync_state", sa.Column(column, sa.Integer(), nullable=True), schema=KNOWLEDGE
        )
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS connectors"))
    op.create_table(
        "pipeline_status",
        sa.Column("system", sa.String(length=32), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("last_run_at", _ts(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("last_ok_at", _ts(), nullable=True),
        sa.Column("last_error_at", _ts(), nullable=True),
        sa.Column("last_error_code", sa.String(length=32), nullable=True),
        sa.Column("failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failures_since", _ts(), nullable=True),
        sa.CheckConstraint("code ~ '^[a-z0-9_]+$'", name=op.f("ck_pipeline_status_code_format")),
        sa.CheckConstraint(
            "direction IN ('read', 'write')", name=op.f("ck_pipeline_status_direction")
        ),
        sa.PrimaryKeyConstraint("system", "direction", name=op.f("pk_pipeline_status")),
        schema=CONNECTORS,
    )


def downgrade() -> None:
    op.drop_table("pipeline_status", schema=CONNECTORS)
    op.execute(sa.text("DROP SCHEMA IF EXISTS connectors"))
    for column in reversed(_REPORT):
        op.drop_column("sync_state", column, schema=KNOWLEDGE)
