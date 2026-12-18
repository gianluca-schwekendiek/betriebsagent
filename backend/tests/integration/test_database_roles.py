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
# Decision 0049: the only way for the API to delete from append-only histories.
DELETING_FUNCTIONS = {
    "knowledge.delete_expired_articles(integer)": "search_path=knowledge, pg_temp",
    "config.delete_expired_changes(integer)": "search_path=config, pg_temp",
}


@pytest.mark.parametrize(("function", "search_path"), DELETING_FUNCTIONS.items())
async def test_deleting_functions_run_as_the_owner_and_only_for_the_api_role(
    database: Database, owner_database: Database, function: str, search_path: str
) -> None:
    query = text(
        "SELECT p.prosecdef, pg_get_userbyid(p.proowner), p.proconfig,"
        " has_function_privilege('app', p.oid, 'EXECUTE'),"
        " has_function_privilege('public', p.oid, 'EXECUTE')"
        " FROM pg_proc p WHERE p.oid = to_regprocedure(:function)"
    )
    async with owner_database.transaction() as session:
        row = (await session.execute(query, {"function": function})).one()
    assert tuple(row) == (True, "app_owner", [search_path], True, False)
    # A period below one day is refused by the function itself.
    call = text(f"SELECT {function.removesuffix('(integer)')}(0)")
    with pytest.raises(DBAPIError, match="days must be at least 1"):
        async with database.transaction() as session:
            await session.execute(call)


async def test_the_assignee_redaction_runs_as_the_owner_and_only_for_the_api_role(
    database: Database, owner_database: Database
) -> None:
    """Decision 0049: the only way for the API to change the history of the settings."""
    query = text(
        "SELECT p.prosecdef, pg_get_userbyid(p.proowner), p.proconfig,"
        " has_function_privilege('app', p.oid, 'EXECUTE'),"
        " has_function_privilege('public', p.oid, 'EXECUTE')"
        " FROM pg_proc p WHERE p.oid = to_regprocedure('config.redact_assignee(text)')"
    )
    async with owner_database.transaction() as session:
        row = (await session.execute(query)).one()
    assert tuple(row) == (True, "app_owner", ["search_path=config, pg_temp"], True, False)
    with pytest.raises(DBAPIError, match="person must not be empty"):
        async with database.transaction() as session:
            await session.execute(text("SELECT config.redact_assignee(' ')"))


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


def _reader(settings: Settings, database: str) -> psycopg.Connection[tuple[object, ...]]:
    """The read-only role for DBeaver (decision 0066)."""
    return psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user="reader",
        password=settings.read_secret("reader_db_password").get_secret_value(),
        dbname=database,
        connect_timeout=5,
        autocommit=True,
    )


def test_the_reader_reads_the_application_but_not_auth(migrated: Settings) -> None:
    with _reader(migrated, migrated.db_name) as connection:
        for table in ("workflows.cases", "knowledge.articles", "audit.case_events"):
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone() is not None  # noqa: S608
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("SELECT count(*) FROM auth.users")


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM workflows.cases",
        "UPDATE workflows.cases SET status = status",
        "TRUNCATE workflows.cases",
        "CREATE TABLE workflows.extra (id int)",
        "CREATE SCHEMA extra",
        "INSERT INTO audit.case_events (case_id) VALUES (gen_random_uuid())",
    ],
)
def test_the_reader_changes_nothing(migrated: Settings, statement: str) -> None:
    with (
        _reader(migrated, migrated.db_name) as connection,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        connection.execute(statement)


async def test_tables_of_later_migrations_are_open_to_the_reader(
    migrated: Settings, owner_database: Database
) -> None:
    async with owner_database.transaction() as session:
        await session.execute(text("CREATE TABLE workflows.later_reader (id int PRIMARY KEY)"))
    try:
        with _reader(migrated, migrated.db_name) as connection:
            assert connection.execute("SELECT count(*) FROM workflows.later_reader").fetchone()
    finally:
        async with owner_database.transaction() as session:
            await session.execute(text("DROP TABLE workflows.later_reader"))


def test_the_reader_reaches_only_the_databases_of_the_application(migrated: Settings) -> None:
    with _reader(migrated, "business_agent_dbos_test"):
        pass
    for foreign in ("n8n", "mocks", "postgres"):
        with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
            _reader(migrated, foreign).close()
