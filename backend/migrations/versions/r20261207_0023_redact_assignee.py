"""config: erase a person of TICKET_ASSIGNEES from the history of the settings

`config.changes` stays append-only for the runtime role (decision 0049). The erasure of a person
named in `TICKET_ASSIGNEES` (`Name=ID`, decision 0030) replaces that person's entries in the old
and new values by "[gelöscht]" and leaves the other people as they were. Like the retention
functions, it belongs to the owner of the schema, runs with its rights, has a fixed
`search_path`, and only the runtime role may call it (PostgreSQL documentation, "Writing
SECURITY DEFINER Functions Safely").

Revision ID: 0023_redact_assignee
Revises: 0022_dashboard
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_redact_assignee"
down_revision: str | Sequence[str] | None = "0022_dashboard"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The runtime role (DB_USER in docker-compose.yml, migration 0017).
RUNTIME_ROLE = "app"
SIGNATURE = "config.redact_assignee(text)"

# A value is a comma-separated list of Name=ID pairs; only the pairs with this name change.
FUNCTION = """
CREATE FUNCTION config.redact_assignee(person text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = config, pg_temp AS $$
DECLARE
    changed integer;
BEGIN
    IF person IS NULL OR btrim(person) = '' THEN
        RAISE EXCEPTION 'person must not be empty';
    END IF;
    WITH redacted AS (
        SELECT c.id,
            (SELECT string_agg(CASE WHEN btrim(split_part(p.pair, '=', 1)) = person
                                    THEN '[gelöscht]' ELSE p.pair END, ',' ORDER BY p.n)
             FROM unnest(string_to_array(c.old_value, ',')) WITH ORDINALITY AS p(pair, n))
                AS old_value,
            (SELECT string_agg(CASE WHEN btrim(split_part(p.pair, '=', 1)) = person
                                    THEN '[gelöscht]' ELSE p.pair END, ',' ORDER BY p.n)
             FROM unnest(string_to_array(c.new_value, ',')) WITH ORDINALITY AS p(pair, n))
                AS new_value
        FROM config.changes c
        WHERE c.key = 'ticket_assignees'
    )
    UPDATE config.changes c
        SET old_value = coalesce(r.old_value, ''), new_value = coalesce(r.new_value, '')
        FROM redacted r
        WHERE c.id = r.id
          AND (coalesce(r.old_value, '') <> c.old_value
               OR coalesce(r.new_value, '') <> c.new_value);
    GET DIAGNOSTICS changed = ROW_COUNT;
    RETURN changed;
END;
$$
"""


def upgrade() -> None:
    # Created, closed to everyone and opened to the runtime role in the same transaction.
    op.execute(sa.text(FUNCTION))
    op.execute(sa.text(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC"))
    op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO {RUNTIME_ROLE}"))


def downgrade() -> None:
    op.execute(sa.text(f"DROP FUNCTION {SIGNATURE}"))
