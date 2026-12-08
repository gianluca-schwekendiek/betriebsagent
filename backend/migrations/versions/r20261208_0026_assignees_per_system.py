"""config: one list of people per ticket system (08.12.2026, addendum to decisions 0030, 0049)

`ticket_assignees` is now the list of mock-tickets; Jira and Zammad get `ticket_assignees_jira`
and `ticket_assignees_zammad`. Until now the one list belonged to whatever ticket system was set.
A value an admin stored for Jira or Zammad therefore moves to the list of the ticket system that
is stored at the time of the migration, with an entry in the history; the list of the mock goes
back to its start value. A ticket system set only in `.env` is not visible here: then nothing
moves (decision 0046: the stored value wins over `.env`).

The erasure of a person (`config.redact_assignee`, migration 0023) now covers all three lists.

Revision ID: 0026_assignees_per_system
Revises: 0025_model_choice
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_assignees_per_system"
down_revision: str | Sequence[str] | None = "0025_model_choice"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SIGNATURE = "config.redact_assignee(text)"


def _function(keys: str) -> str:
    """The function of migration 0023 for the given list of keys; only constants of this file."""
    return f"""
CREATE OR REPLACE FUNCTION config.redact_assignee(person text) RETURNS integer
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
        WHERE c.key IN ({keys})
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
"""  # noqa: S608


# The stored list moves to the list of the stored ticket system, if that is Jira or Zammad.
MOVE = """
WITH moved AS (
    SELECT 'ticket_assignees_' || s.value AS key, a.value
    FROM config.entries a
    JOIN config.entries s ON s.key = 'ticket_system'
    WHERE a.key = 'ticket_assignees' AND s.value IN ('jira', 'zammad')
), inserted AS (
    INSERT INTO config.entries (key, value, changed_by)
    SELECT key, value, NULL FROM moved
    ON CONFLICT (key) DO NOTHING
    RETURNING key, value
), recorded AS (
    INSERT INTO config.changes (id, key, action, old_value, new_value, changed_by)
    SELECT gen_random_uuid(), key, 'set', '', value, NULL FROM inserted
    RETURNING key
), cleared AS (
    DELETE FROM config.entries a
    WHERE a.key = 'ticket_assignees' AND EXISTS (SELECT 1 FROM inserted)
    RETURNING a.value
)
INSERT INTO config.changes (id, key, action, old_value, new_value, changed_by)
SELECT gen_random_uuid(), 'ticket_assignees', 'reset', value, '', NULL FROM cleared
"""


def upgrade() -> None:
    op.execute(
        sa.text(_function("'ticket_assignees', 'ticket_assignees_jira', 'ticket_assignees_zammad'"))
    )
    op.execute(sa.text(MOVE))


def downgrade() -> None:
    # The lists of Jira and Zammad stay as rows; the code before this migration ignores them.
    op.execute(sa.text(_function("'ticket_assignees'")))
