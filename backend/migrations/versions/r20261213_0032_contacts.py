"""contacts: levels per address or domain for answers to mails (decision 0063)

Revision ID: 0032_contacts
Revises: 0031_user_preferences
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_contacts"
down_revision: str | Sequence[str] | None = "0031_user_preferences"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "contacts"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS contacts"))
    op.create_table(
        "entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("pattern", sa.String(length=254), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=True),
        sa.Column("customer_name", sa.String(length=200), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("changed_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("level IN ('blocked', 'public', 'own')", name=op.f("ck_entries_level")),
        sa.CheckConstraint(
            "(level = 'own') = (customer_id IS NOT NULL)", name=op.f("ck_entries_customer")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_entries")),
        sa.UniqueConstraint("pattern", name=op.f("uq_entries_pattern")),
        schema=SCHEMA,
    )
    op.create_table(
        "changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("pattern", sa.String(length=254), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("old_level", sa.String(length=16), nullable=True),
        sa.Column("new_level", sa.String(length=16), nullable=True),
        sa.Column("old_customer_id", sa.String(length=64), nullable=True),
        sa.Column("new_customer_id", sa.String(length=64), nullable=True),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("changed_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "action IN ('create', 'update', 'delete')", name=op.f("ck_changes_action")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_changes")),
        schema=SCHEMA,
    )
    op.create_index(op.f("ix_changes_pattern"), "changes", ["pattern"], schema=SCHEMA)
    op.create_index(op.f("ix_changes_changed_by"), "changes", ["changed_by"], schema=SCHEMA)
    op.create_index(op.f("ix_changes_changed_at"), "changes", ["changed_at"], schema=SCHEMA)
    # The result of the sender check of the mailbox for the mail a case answers.
    op.add_column(
        "mail_cases",
        sa.Column("authenticated", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="workflows",
    )


def downgrade() -> None:
    op.drop_column("mail_cases", "authenticated", schema="workflows")
    op.drop_index(op.f("ix_changes_changed_at"), table_name="changes", schema=SCHEMA)
    op.drop_index(op.f("ix_changes_changed_by"), table_name="changes", schema=SCHEMA)
    op.drop_index(op.f("ix_changes_pattern"), table_name="changes", schema=SCHEMA)
    op.drop_table("changes", schema=SCHEMA)
    op.drop_table("entries", schema=SCHEMA)
    op.execute(sa.text("DROP SCHEMA IF EXISTS contacts"))
