"""config: operating values an admin changed, and their history (decisions 0034, 0046)

`config.changes` is append-only: the runtime role may only insert and read.

Revision ID: 0019_config
Revises: 0018_admin_role
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_config"
down_revision: str | Sequence[str] | None = "0018_admin_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "config"
# The runtime role (DB_USER in docker-compose.yml, migration 0017).
RUNTIME_ROLE = "app"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS config"))
    op.create_table(
        "entries",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("changed_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_entries")),
        schema=SCHEMA,
    )
    op.create_table(
        "changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("old_value", sa.Text(), nullable=False),
        sa.Column("new_value", sa.Text(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("changed_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("action IN ('set', 'reset')", name=op.f("ck_changes_action")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_changes")),
        schema=SCHEMA,
    )
    op.create_index(op.f("ix_changes_key"), "changes", ["key"], schema=SCHEMA)
    op.create_index(op.f("ix_changes_changed_by"), "changes", ["changed_by"], schema=SCHEMA)
    op.create_index(op.f("ix_changes_changed_at"), "changes", ["changed_at"], schema=SCHEMA)
    op.execute(sa.text(f"REVOKE UPDATE, DELETE ON config.changes FROM {RUNTIME_ROLE}"))


def downgrade() -> None:
    op.drop_table("changes", schema=SCHEMA)
    op.drop_table("entries", schema=SCHEMA)
    op.execute(sa.text("DROP SCHEMA IF EXISTS config"))
