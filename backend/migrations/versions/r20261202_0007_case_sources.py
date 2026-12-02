"""workflows: knowledge sources cited by the answer of a case

Revision ID: 0007_case_sources
Revises: 0006_knowledge
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_case_sources"
down_revision: str | Sequence[str] | None = "0006_knowledge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "cases",
        sa.Column("answer_sources", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="workflows",
    )


def downgrade() -> None:
    op.drop_column("cases", "answer_sources", schema="workflows")
