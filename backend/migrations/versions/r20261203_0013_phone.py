"""channels and workflows: calls over sipgate Flow (milestone 7)

Revision ID: 0013_phone
Revises: 0012_invoices
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_phone"
down_revision: str | Sequence[str] | None = "0012_invoices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANNELS = "channels"
WORKFLOWS = "workflows"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.drop_constraint(op.f("ck_conversations_channel"), "conversations", schema=CHANNELS)
    op.create_check_constraint(
        op.f("ck_conversations_channel"),
        "conversations",
        "channel IN ('web', 'slack', 'phone')",
        schema=CHANNELS,
    )
    op.drop_constraint(op.f("ck_cases_task"), "cases", schema=WORKFLOWS)
    op.create_check_constraint(
        op.f("ck_cases_task"),
        "cases",
        "task IN ('support', 'triage', 'invoice', 'phone')",
        schema=WORKFLOWS,
    )
    op.create_table(
        "phone_calls",
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("retries", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("hold_lines", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("questions", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("caller_hmac", sa.String(length=64), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("pending_message_id", sa.Uuid(), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=True),
        sa.Column("created_at", _ts(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", _ts(), server_default=sa.func.now(), nullable=False),
        sa.Column("ended_at", _ts(), nullable=True),
        sa.CheckConstraint(
            "state IN ('consent', 'talking', 'waiting', 'transfer', 'transferring', 'closing', "
            "'ended')",
            name=op.f("ck_phone_calls_state"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            [f"{CHANNELS}.conversations.id"],
            name=op.f("fk_phone_calls_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("session_id", name=op.f("pk_phone_calls")),
        schema=CHANNELS,
    )
    for column in ("caller_hmac", "conversation_id", "created_at"):
        op.create_index(op.f(f"ix_phone_calls_{column}"), "phone_calls", [column], schema=CHANNELS)


def downgrade() -> None:
    """Removes calls with their conversations and cases: the older code knows no such channel."""
    op.drop_table("phone_calls", schema=CHANNELS)
    op.execute(sa.text("DELETE FROM channels.conversations WHERE channel = 'phone'"))
    op.drop_constraint(op.f("ck_conversations_channel"), "conversations", schema=CHANNELS)
    op.create_check_constraint(
        op.f("ck_conversations_channel"),
        "conversations",
        "channel IN ('web', 'slack')",
        schema=CHANNELS,
    )
    # Approvals of calls hold what callers said; executions go with them (cascade).
    op.execute(
        sa.text(
            "DELETE FROM approvals.approvals WHERE case_id IN"
            " (SELECT id FROM workflows.cases WHERE task = 'phone')"
        )
    )
    op.execute(sa.text("DELETE FROM workflows.cases WHERE task = 'phone'"))
    op.drop_constraint(op.f("ck_cases_task"), "cases", schema=WORKFLOWS)
    op.create_check_constraint(
        op.f("ck_cases_task"),
        "cases",
        "task IN ('support', 'triage', 'invoice')",
        schema=WORKFLOWS,
    )
