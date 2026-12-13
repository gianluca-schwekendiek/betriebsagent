"""workflows: cases that count for the daily limit of a person (decision 0064)

Revision ID: 0033_daily_limits
Revises: 0032_contacts
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033_daily_limits"
down_revision: str | Sequence[str] | None = "0032_contacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "cases",
        sa.Column("counted", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="workflows",
    )


def downgrade() -> None:
    op.drop_column("cases", "counted", schema="workflows")
