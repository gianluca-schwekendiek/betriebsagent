"""dashboard: start pages per person and the defaults management sets per role (decision 0051)

Revision ID: 0022_dashboard
Revises: 0021_retention_articles_settings
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022_dashboard"
down_revision: str | Sequence[str] | None = "0021_retention_articles_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "dashboard"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS dashboard"))
    op.create_table(
        "user_layouts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("tiles", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_layouts")),
        schema=SCHEMA,
    )
    op.create_table(
        "role_defaults",
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("tiles", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("allowed", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("role", name=op.f("pk_role_defaults")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("role_defaults", schema=SCHEMA)
    op.drop_table("user_layouts", schema=SCHEMA)
