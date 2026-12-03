"""workflows: incoming invoices and the read position of the mailbox (milestone 6)

Revision ID: 0012_invoices
Revises: 0011_slack_links
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_invoices"
down_revision: str | Sequence[str] | None = "0011_slack_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "workflows"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_cases_task"), "cases", schema=SCHEMA)
    op.create_check_constraint(
        op.f("ck_cases_task"), "cases", "task IN ('support', 'triage', 'invoice')", schema=SCHEMA
    )
    op.create_table(
        "invoices",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("file_name", sa.String(length=200), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("mail_message_id", sa.String(length=64), nullable=True),
        sa.Column("mail_sender", sa.String(length=254), nullable=True),
        sa.Column("read_result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("fields", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("fields_source", sa.String(length=16), nullable=True),
        sa.Column("supplier", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("order_total", sa.String(length=32), nullable=True),
        sa.Column("issues", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("proposal", sa.String(length=8), nullable=True),
        sa.Column("booking_key", sa.String(length=160), nullable=True),
        sa.Column("query_case_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("proposal IN ('book', 'query')", name=op.f("ck_invoices_proposal")),
        sa.CheckConstraint("source IN ('upload', 'mail')", name=op.f("ck_invoices_source")),
        sa.ForeignKeyConstraint(
            ["case_id"],
            [f"{SCHEMA}.cases.id"],
            name=op.f("fk_invoices_case_id_cases"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("case_id", name=op.f("pk_invoices")),
        schema=SCHEMA,
    )
    op.create_index(op.f("ix_invoices_sha256"), "invoices", ["sha256"], schema=SCHEMA)
    op.create_index(
        "uq_invoices_booking_key",
        "invoices",
        ["booking_key"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("booking_key IS NOT NULL"),
    )
    op.create_table(
        "mailbox_state",
        sa.Column("system", sa.String(length=32), nullable=False),
        sa.Column("last_message_id", sa.String(length=64), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("system", name=op.f("pk_mailbox_state")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    """Removes incoming invoices with their cases: the older code knows no such task."""
    op.drop_table("mailbox_state", schema=SCHEMA)
    op.drop_index("uq_invoices_booking_key", table_name="invoices", schema=SCHEMA)
    op.drop_index(op.f("ix_invoices_sha256"), table_name="invoices", schema=SCHEMA)
    op.drop_table("invoices", schema=SCHEMA)
    op.execute(sa.text("DELETE FROM workflows.cases WHERE task = 'invoice'"))
    op.drop_constraint(op.f("ck_cases_task"), "cases", schema=SCHEMA)
    op.create_check_constraint(
        op.f("ck_cases_task"), "cases", "task IN ('support', 'triage')", schema=SCHEMA
    )
