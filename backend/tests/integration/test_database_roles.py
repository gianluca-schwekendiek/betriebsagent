"""Database roles (milestone 9): app only reads and writes data, every role only its databases.

That app still adds and reads events, test_audit.py shows: it runs as app.
"""

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db import Database
from app.core.settings import Settings

pytestmark = pytest.mark.anyio

DENIED = "permission denied|must be owner"


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit.case_events SET code = 'changed'",
        "DELETE FROM audit.case_events",
        "TRUNCATE audit.case_events",
        "ALTER TABLE audit.case_events DISABLE TRIGGER case_events_append_only",
        "ALTER TABLE audit.case_events DISABLE TRIGGER ALL",
        "DROP TRIGGER case_events_append_only ON audit.case_events",
    ],
)
async def test_the_api_role_can_neither_change_events_nor_their_guard(
    database: Database, statement: str
) -> None:
    with pytest.raises(DBAPIError, match=DENIED):
        async with database.transaction() as session:
            await session.execute(text(statement))


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE auth.extra (id int)",
        "CREATE SCHEMA extra",
        "ALTER TABLE auth.users ADD COLUMN extra int",
        "DROP TABLE workflows.cases",
        "TRUNCATE auth.sessions",
        "CREATE TEMPORARY TABLE extra (id int)",
    ],
)
async def test_the_api_role_changes_no_schema(database: Database, statement: str) -> None:
    with pytest.raises(DBAPIError, match=DENIED):
        async with database.transaction() as session:
            await session.execute(text(statement))


async def test_tables_of_later_migrations_are_open_to_the_api_role(
    database: Database, owner_database: Database
) -> None:
    """Default privileges of the owner: a new table needs no grant of its own."""
    async with owner_database.transaction() as session:
        await session.execute(text("CREATE TABLE workflows.later_table (id int PRIMARY KEY)"))
    try:
        async with database.transaction() as session:
            await session.execute(text("INSERT INTO workflows.later_table VALUES (1)"))
            await session.execute(text("UPDATE workflows.later_table SET id = 2"))
            assert await session.scalar(text("SELECT id FROM workflows.later_table")) == 2
            await session.execute(text("DELETE FROM workflows.later_table"))
    finally:
        async with owner_database.transaction() as session:
            await session.execute(text("DROP TABLE workflows.later_table"))


def _connect(settings: Settings, user: str, secret: str, database: str) -> None:
    password = settings.read_secret(secret).get_secret_value()
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=user,
        password=password,
        dbname=database,
        connect_timeout=5,
    ):
        pass


@pytest.mark.parametrize(
    ("user", "secret", "database"),
    [
        ("app", "app_db_password", "n8n"),
        ("app", "app_db_password", "mocks"),
        ("app", "app_db_password", "postgres"),
        ("n8n", "n8n_db_password", "business_agent"),
        ("n8n", "n8n_db_password", "business_agent_dbos"),
        ("mocks", "mocks_db_password", "business_agent"),
        ("mocks", "mocks_db_password", "n8n"),
    ],
)
def test_no_role_connects_to_a_foreign_database(
    migrated: Settings, user: str, secret: str, database: str
) -> None:
    with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
        _connect(migrated, user, secret, database)


@pytest.mark.parametrize(
    ("user", "secret", "database"),
    [
        ("app", "app_db_password", "business_agent_test"),
        ("app", "app_db_password", "business_agent_dbos_test"),
        ("n8n", "n8n_db_password", "n8n"),
        ("mocks", "mocks_db_password", "mocks_test"),
    ],
)
def test_each_role_still_reaches_its_own_databases(
    migrated: Settings, user: str, secret: str, database: str
) -> None:
    _connect(migrated, user, secret, database)
