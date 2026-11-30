"""workflows: cases

Revision ID: 0004_workflows
Revises: 0003_approvals
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_workflows"
down_revision: str | Sequence[str] | None = "0003_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "workflows"


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS workflows"))
    op.create_table(
        "cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("area", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=True),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("request_text", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('new', 'waiting', 'unclear', 'completed', 'needs_human')",
            name=op.f("ck_cases_status"),
        ),
        sa.CheckConstraint(
            "(status IN ('completed', 'needs_human')) = (closed_at IS NOT NULL)",
            name=op.f("ck_cases_closed"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cases")),
        schema=SCHEMA,
    )
    for column in ("area", "status", "requested_by"):
        op.create_index(op.f(f"ix_cases_{column}"), "cases", [column], schema=SCHEMA)


def downgrade() -> None:
    op.drop_table("cases", schema=SCHEMA)
    op.execute(sa.text("DROP SCHEMA IF EXISTS workflows"))
