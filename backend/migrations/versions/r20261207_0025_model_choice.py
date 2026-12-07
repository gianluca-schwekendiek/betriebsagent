"""channels, workflows: the model a person chose for a chat or a test request (decision 0054)

`channels.conversations.model` is the choice for the next message, `workflows.cases.model` already
says which model ran; `workflows.cases.requested_model` keeps the choice for a run after a
restart. `channels.messages.model` names the model that wrote a reply. None means the task's
model, as before.

Revision ID: 0025_model_choice
Revises: 0024_connections
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_model_choice"
down_revision: str | Sequence[str] | None = "0024_connections"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (
    ("channels", "conversations", "model"),
    ("channels", "messages", "model"),
    ("workflows", "cases", "requested_model"),
)


def upgrade() -> None:
    for schema, table, column in _COLUMNS:
        op.add_column(table, sa.Column(column, sa.String(length=128), nullable=True), schema=schema)


def downgrade() -> None:
    for schema, table, column in reversed(_COLUMNS):
        op.drop_column(table, column, schema=schema)
