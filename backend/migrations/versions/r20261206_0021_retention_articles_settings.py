"""privacy, knowledge, config: retention periods for articles and for the history of the settings

Two new rows in `privacy.retention_rules`, off at first. `knowledge.article_versions` and
`config.changes` stay append-only for the runtime role: it may only run one function per module
that deletes rows older than the given period (decision 0049). The functions belong to the owner
of the schema and run with its rights; `search_path` is fixed, and only the runtime role may call
them (PostgreSQL documentation, "Writing SECURITY DEFINER Functions Safely").

Revision ID: 0021_retention_articles_settings
Revises: 0020_knowledge_articles
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_retention_articles_settings"
down_revision: str | Sequence[str] | None = "0020_knowledge_articles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The runtime role (DB_USER in docker-compose.yml, migration 0017).
RUNTIME_ROLE = "app"
NEW_RULES = ("articles", "settings_history")

# Old versions go, the current one of every article stays; an archived article goes completely
# once its archiving is older than the period. The article rows are locked first, so a revert or
# an edit at the same moment waits instead of reading a version that is just being deleted.
ARTICLES_FUNCTION = """
CREATE FUNCTION knowledge.delete_expired_articles(days integer) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = knowledge, pg_temp AS $$
DECLARE
    cutoff timestamptz;
    removed integer;
    archived_removed integer;
BEGIN
    IF days IS NULL OR days < 1 THEN
        RAISE EXCEPTION 'days must be at least 1';
    END IF;
    cutoff := now() - make_interval(days => days);
    PERFORM 1 FROM knowledge.articles a
        WHERE (a.archived AND a.updated_at < cutoff)
           OR EXISTS (SELECT 1 FROM knowledge.article_versions v
                      WHERE v.article_id = a.id AND v.version <> a.version
                        AND v.changed_at < cutoff)
        ORDER BY a.id FOR UPDATE;
    DELETE FROM knowledge.article_versions v USING knowledge.articles a
        WHERE v.article_id = a.id AND v.version <> a.version AND v.changed_at < cutoff;
    GET DIAGNOSTICS removed = ROW_COUNT;
    DELETE FROM knowledge.article_versions v USING knowledge.articles a
        WHERE v.article_id = a.id AND a.archived AND a.updated_at < cutoff;
    GET DIAGNOSTICS archived_removed = ROW_COUNT;
    DELETE FROM knowledge.articles a WHERE a.archived AND a.updated_at < cutoff;
    RETURN removed + archived_removed;
END;
$$
"""

SETTINGS_FUNCTION = """
CREATE FUNCTION config.delete_expired_changes(days integer) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = config, pg_temp AS $$
DECLARE
    removed integer;
BEGIN
    IF days IS NULL OR days < 1 THEN
        RAISE EXCEPTION 'days must be at least 1';
    END IF;
    DELETE FROM config.changes WHERE changed_at < now() - make_interval(days => days);
    GET DIAGNOSTICS removed = ROW_COUNT;
    RETURN removed;
END;
$$
"""

FUNCTIONS = (
    ("knowledge.delete_expired_articles(integer)", ARTICLES_FUNCTION),
    ("config.delete_expired_changes(integer)", SETTINGS_FUNCTION),
)


def upgrade() -> None:
    rules = sa.table("retention_rules", sa.column("data_type"), schema="privacy")
    op.bulk_insert(rules, [{"data_type": name} for name in NEW_RULES])
    for column in ("deleted_article_versions", "deleted_setting_changes"):
        op.add_column(
            "retention_runs",
            sa.Column(column, sa.Integer(), server_default=sa.text("0"), nullable=False),
            schema="privacy",
        )
    # Created, closed to everyone and opened to the runtime role in the same transaction.
    for signature, body in FUNCTIONS:
        op.execute(sa.text(body))
        op.execute(sa.text(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION {signature} TO {RUNTIME_ROLE}"))


def downgrade() -> None:
    for signature, _ in FUNCTIONS:
        op.execute(sa.text(f"DROP FUNCTION {signature}"))
    for column in ("deleted_setting_changes", "deleted_article_versions"):
        op.drop_column("retention_runs", column, schema="privacy")
    op.execute(
        sa.text(
            "DELETE FROM privacy.retention_rules"
            " WHERE data_type IN ('articles', 'settings_history')"
        )
    )
