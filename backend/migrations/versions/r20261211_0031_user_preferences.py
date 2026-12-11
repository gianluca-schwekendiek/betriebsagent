"""dashboard: the currency of the model costs per person (11.12.2026)

Revision ID: 0031_user_preferences
Revises: 0030_article_kind
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_user_preferences"
down_revision: str | Sequence[str] | None = "0030_article_kind"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "dashboard"


def upgrade() -> None:
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("currency IN ('USD', 'EUR')", name=op.f("ck_user_preferences_currency")),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_preferences")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    """The choice of the currency is lost; everyone sees US dollars again."""
    op.drop_table("user_preferences", schema=SCHEMA)
