"""connectors: systems an admin connected on the page Pipelines, and their history (decision 0053)

`connectors.connection_changes` is append-only: the runtime role may only insert and read. No
table holds a credential: those go once through the app into n8n.

Revision ID: 0024_connections
Revises: 0023_redact_assignee
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_connections"
down_revision: str | Sequence[str] | None = "0023_redact_assignee"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "connectors"
# The runtime role (DB_USER in docker-compose.yml, migration 0017).
RUNTIME_ROLE = "app"
_CODE = "code IS NULL OR code ~ '^[a-z0-9_]+$'"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "connections",
        sa.Column("system", sa.String(length=32), nullable=False),
        sa.Column("site", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=True),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("changed_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('connected', 'failed', 'disconnected')",
            name=op.f("ck_connections_status"),
        ),
        sa.CheckConstraint(_CODE, name=op.f("ck_connections_code_format")),
        sa.PrimaryKeyConstraint("system", name=op.f("pk_connections")),
        schema=SCHEMA,
    )
    op.create_table(
        "connection_changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("system", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("site", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=True),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("changed_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "action IN ('connect', 'disconnect')", name=op.f("ck_connection_changes_action")
        ),
        sa.CheckConstraint(_CODE, name=op.f("ck_connection_changes_code_format")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connection_changes")),
        schema=SCHEMA,
    )
    for column in ("system", "changed_by", "changed_at"):
        op.create_index(
            op.f(f"ix_connection_changes_{column}"),
            "connection_changes",
            [column],
            schema=SCHEMA,
        )
    op.execute(
        sa.text(f"REVOKE UPDATE, DELETE ON connectors.connection_changes FROM {RUNTIME_ROLE}")
    )


def downgrade() -> None:
    op.drop_table("connection_changes", schema=SCHEMA)
    op.drop_table("connections", schema=SCHEMA)
