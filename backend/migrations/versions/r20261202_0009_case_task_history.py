"""workflows: task and conversation history of a case

Revision ID: 0009_case_task_history
Revises: 0008_case_events_created_at
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_case_task_history"
down_revision: str | Sequence[str] | None = "0008_case_events_created_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "workflows"


def upgrade() -> None:
    op.add_column(
        "cases",
        sa.Column("task", sa.String(length=16), server_default="support", nullable=False),
        schema=SCHEMA,
    )
    op.add_column(
        "cases",
        sa.Column("history", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        op.f("ck_cases_task"), "cases", "task IN ('support', 'triage')", schema=SCHEMA
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_cases_task"), "cases", schema=SCHEMA)
    op.drop_column("cases", "history", schema=SCHEMA)
    op.drop_column("cases", "task", schema=SCHEMA)
