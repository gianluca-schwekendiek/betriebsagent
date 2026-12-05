"""roles: app only reads and writes data, app_owner owns the schemas (milestone 9)

The migrations run as app_owner, which owns every schema of the application (db-bootstrap hands
existing objects over). The API connects as app: SELECT, INSERT, UPDATE and DELETE, no DDL, no
TRUNCATE, and on audit.case_events only INSERT and SELECT. Tables of later migrations get the
same rights through default privileges; an append-only table must revoke UPDATE and DELETE itself.

Revision ID: 0017_runtime_role
Revises: 0016_setup_code
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_runtime_role"
down_revision: str | Sequence[str] | None = "0016_setup_code"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The runtime role (DB_USER in docker-compose.yml, ops/postgres/bootstrap.sql).
RUNTIME_ROLE = "app"
DATA = "SELECT, INSERT, UPDATE, DELETE"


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
        op.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO {RUNTIME_ROLE}')
        op.execute(f'GRANT {DATA} ON ALL TABLES IN SCHEMA "{schema}" TO {RUNTIME_ROLE}')
        op.execute(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA "{schema}" TO {RUNTIME_ROLE}')
    # Append-only (CLAUDE.md, migration 0002): the trigger stays as a second line.
    op.execute(f"REVOKE UPDATE, DELETE ON audit.case_events FROM {RUNTIME_ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES GRANT USAGE ON SCHEMAS TO {RUNTIME_ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES GRANT {DATA} ON TABLES TO {RUNTIME_ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES GRANT USAGE, SELECT ON SEQUENCES TO {RUNTIME_ROLE}")


def downgrade() -> None:
    # Only the constants above go into the statement.
    sequences = f"ALTER DEFAULT PRIVILEGES REVOKE USAGE, SELECT ON SEQUENCES FROM {RUNTIME_ROLE}"  # noqa: S608
    op.execute(sequences)
    op.execute(f"ALTER DEFAULT PRIVILEGES REVOKE {DATA} ON TABLES FROM {RUNTIME_ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES REVOKE USAGE ON SCHEMAS FROM {RUNTIME_ROLE}")
    for schema in _own_schemas():
        op.execute(f'REVOKE ALL ON ALL SEQUENCES IN SCHEMA "{schema}" FROM {RUNTIME_ROLE}')
        op.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA "{schema}" FROM {RUNTIME_ROLE}')
        op.execute(f'REVOKE USAGE ON SCHEMA "{schema}" FROM {RUNTIME_ROLE}')
