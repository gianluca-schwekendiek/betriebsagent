"""knowledge: remove the state of the ticket sources with a hyphen in their name (08.12.2026)

PR E named the ticket sources of Jira and Zammad `tickets-jira` and `tickets-zammad`. Documents
refuse that name (check `source_format`: lower-case letters and underscores), so no document was
stored; only their sync state was. The sources are now `tickets_jira` and `tickets_zammad`; the
old states would stay on the dashboard as sources that never run again.

Revision ID: 0027_ticket_source_names
Revises: 0026_assignees_per_system
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_ticket_source_names"
down_revision: str | Sequence[str] | None = "0026_assignees_per_system"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM knowledge.sync_state WHERE source IN ('tickets-jira', 'tickets-zammad')"
        )
    )


def downgrade() -> None:
    # Nothing to restore: the states belonged to sources that never stored a document.
    pass
