"""audit: index on case_events.created_at for the daily cost limit

Revision ID: 0008_case_events_created_at
Revises: 0007_case_sources
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008_case_events_created_at"
down_revision: str | Sequence[str] | None = "0007_case_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "audit"


def upgrade() -> None:
    op.create_index(op.f("ix_case_events_created_at"), "case_events", ["created_at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index(op.f("ix_case_events_created_at"), table_name="case_events", schema=SCHEMA)
