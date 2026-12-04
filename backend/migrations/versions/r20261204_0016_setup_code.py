"""auth: one-time code for setting up the second factor (milestone 9)

Revision ID: 0016_setup_code
Revises: 0015_benchmark
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_setup_code"
down_revision: str | Sequence[str] | None = "0015_benchmark"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("setup_code_hash", sa.LargeBinary()), schema="auth")
    op.add_column(
        "users", sa.Column("setup_code_expires_at", sa.DateTime(timezone=True)), schema="auth"
    )


def downgrade() -> None:
    op.drop_column("users", "setup_code_expires_at", schema="auth")
    op.drop_column("users", "setup_code_hash", schema="auth")
