"""auth: role admin for the operating settings (decisions 0034, 0046)

Only `python -m app.auth.cli grant-role` gives it; it does not include management.

Revision ID: 0018_admin_role
Revises: 0017_runtime_role
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_admin_role"
down_revision: str | Sequence[str] | None = "0017_runtime_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(sa.text("INSERT INTO auth.roles (code, name) VALUES ('admin', 'Administration')"))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM auth.user_roles WHERE role_code = 'admin'"))
    op.execute(sa.text("DELETE FROM auth.roles WHERE code = 'admin'"))
