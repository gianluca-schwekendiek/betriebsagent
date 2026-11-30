"""audit: append-only case events

Revision ID: 0002_audit
Revises: 0001_auth
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_audit"
down_revision: str | Sequence[str] | None = "0001_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "audit"

REJECT_FUNCTION = """
CREATE FUNCTION audit.reject_case_event_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit.case_events is append-only' USING ERRCODE = 'restrict_violation';
END
$$
"""
# Statement level: TRUNCATE has no row triggers. Autogenerate does not see triggers; a test does.
REJECT_TRIGGER = """
CREATE TRIGGER case_events_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON audit.case_events
FOR EACH STATEMENT EXECUTE FUNCTION audit.reject_case_event_change()
"""


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS audit"))
    op.create_table(
        "case_events",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("area", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=16), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("approval_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(length=64), nullable=True),
        sa.Column("tool", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor IN ('user', 'agent', 'system')", name=op.f("ck_case_events_actor")
        ),
        sa.CheckConstraint(
            "(actor = 'user') = (actor_user_id IS NOT NULL)",
            name=op.f("ck_case_events_actor_user"),
        ),
        sa.CheckConstraint(r"kind ~ '^[a-z_]+\.[a-z_]+$'", name=op.f("ck_case_events_kind_format")),
        sa.CheckConstraint("area ~ '^[a-z_]+$'", name=op.f("ck_case_events_area_format")),
        sa.CheckConstraint("code ~ '^[a-z0-9_]+$'", name=op.f("ck_case_events_code_format")),
        sa.CheckConstraint("tool ~ '^[a-z0-9_]+$'", name=op.f("ck_case_events_tool_format")),
        sa.CheckConstraint(
            "model ~ '^[A-Za-z0-9._:-]+$'", name=op.f("ck_case_events_model_format")
        ),
        sa.PrimaryKeyConstraint("seq", name=op.f("pk_case_events")),
        sa.UniqueConstraint("id", name=op.f("uq_case_events_id")),
        schema=SCHEMA,
    )
    op.create_index(op.f("ix_case_events_case_id"), "case_events", ["case_id"], schema=SCHEMA)
    op.create_index(
        op.f("ix_case_events_actor_user_id"), "case_events", ["actor_user_id"], schema=SCHEMA
    )
    op.execute(sa.text(REJECT_FUNCTION))
    op.execute(sa.text(REJECT_TRIGGER))


def downgrade() -> None:
    op.drop_table("case_events", schema=SCHEMA)
    op.execute(sa.text("DROP FUNCTION audit.reject_case_event_change()"))
    op.execute(sa.text("DROP SCHEMA IF EXISTS audit"))
