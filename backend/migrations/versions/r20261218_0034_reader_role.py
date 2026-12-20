"""roles: reader may read every schema of the application except auth (decision 0066)

The role reader (ops/postgres/bootstrap.sql) is for reading the server's database with DBeaver.
It gets USAGE and SELECT on the schemas that exist now, except auth with the password hashes and
second factors, and through default privileges of the owner also on later tables and schemas. auth
is older than this migration, so the default privilege on schemas never reaches it.

Revision ID: 0034_reader_role
Revises: 0033_daily_limits
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034_reader_role"
down_revision: str | Sequence[str] | None = "0033_daily_limits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

READER = "reader"
# Never readable: password hashes, second factors, sessions.
CLOSED = "auth"


def _own_schemas() -> list[str]:
    rows = op.get_bind().execute(
        sa.text(
            "SELECT nspname FROM pg_namespace"
            " WHERE nspowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)"
            " AND nspname <> 'public' ORDER BY nspname"
        )
    )
    return [str(row[0]) for row in rows]


def upgrade() -> None:
    for schema in _own_schemas():
        if schema == CLOSED:
            op.execute(f'REVOKE ALL ON SCHEMA "{schema}" FROM {READER}')
            continue
        op.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO {READER}')
        op.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA "{schema}" TO {READER}')
        op.execute(f'GRANT SELECT ON ALL SEQUENCES IN SCHEMA "{schema}" TO {READER}')
    op.execute(f"ALTER DEFAULT PRIVILEGES GRANT USAGE ON SCHEMAS TO {READER}")
    op.execute(f"ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO {READER}")
    op.execute(f"ALTER DEFAULT PRIVILEGES GRANT SELECT ON SEQUENCES TO {READER}")


def downgrade() -> None:
    # Only the constants above go into the statements.
    op.execute(f"ALTER DEFAULT PRIVILEGES REVOKE SELECT ON SEQUENCES FROM {READER}")  # noqa: S608
    op.execute(f"ALTER DEFAULT PRIVILEGES REVOKE SELECT ON TABLES FROM {READER}")  # noqa: S608
    op.execute(f"ALTER DEFAULT PRIVILEGES REVOKE USAGE ON SCHEMAS FROM {READER}")
    for schema in _own_schemas():
        op.execute(f'REVOKE ALL ON ALL SEQUENCES IN SCHEMA "{schema}" FROM {READER}')
        op.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA "{schema}" FROM {READER}')
        op.execute(f'REVOKE USAGE ON SCHEMA "{schema}" FROM {READER}')
