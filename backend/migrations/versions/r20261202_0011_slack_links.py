"""channels: links between Slack and app accounts, and their one-time codes

Revision ID: 0011_slack_links
Revises: 0010_channels
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_slack_links"
down_revision: str | Sequence[str] | None = "0010_channels"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "channels"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "slack_links",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("slack_user_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", _ts(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_slack_links")),
        sa.UniqueConstraint("team_id", "slack_user_id", name=op.f("uq_slack_links_slack_user")),
        schema=SCHEMA,
    )
    op.create_table(
        "slack_link_codes",
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", _ts(), nullable=False),
        sa.Column("created_at", _ts(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("code_hash", name=op.f("pk_slack_link_codes")),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_slack_link_codes_user_id"), "slack_link_codes", ["user_id"], schema=SCHEMA
    )


def downgrade() -> None:
    op.drop_table("slack_link_codes", schema=SCHEMA)
    op.drop_table("slack_links", schema=SCHEMA)
