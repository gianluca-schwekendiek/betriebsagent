"""workflows: cases of the task `mail`, a suggested answer to a new mail (decision 0060)

Revision ID: 0028_mail_task
Revises: 0027_ticket_source_names
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028_mail_task"
down_revision: str | Sequence[str] | None = "0027_ticket_source_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORKFLOWS = "workflows"


def _tasks(tasks: str) -> None:
    op.drop_constraint(op.f("ck_cases_task"), "cases", schema=WORKFLOWS)
    op.create_check_constraint(
        op.f("ck_cases_task"), "cases", f"task IN ({tasks})", schema=WORKFLOWS
    )


def upgrade() -> None:
    _tasks("'support', 'triage', 'invoice', 'phone', 'mail'")


def downgrade() -> None:
    """Removes the cases of the task `mail` with their approvals, as 0013 does for calls: the
    older code knows no such task. Approvals hold the drafted mails; executions go with them."""
    op.execute(
        sa.text(
            "DELETE FROM approvals.approvals WHERE case_id IN"
            " (SELECT id FROM workflows.cases WHERE task = 'mail')"
        )
    )
    op.execute(sa.text("DELETE FROM workflows.cases WHERE task = 'mail'"))
    _tasks("'support', 'triage', 'invoice', 'phone'")
