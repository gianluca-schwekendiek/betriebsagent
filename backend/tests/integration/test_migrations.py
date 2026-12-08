from alembic import command
from sqlalchemy import create_engine, text

from app.core.db import owner_database_url
from app.core.settings import Settings
from tests.integration.helpers import alembic_config


def test_models_match_migrations_and_downgrade_works(migrated: Settings) -> None:
    cfg = alembic_config(migrated)
    command.check(cfg)  # raises when models and migrations differ
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    command.check(cfg)


def test_the_stored_list_of_people_moves_to_the_stored_ticket_system(migrated: Settings) -> None:
    """Migration 0026: the one list belonged to the ticket system that was set. As on the server
    on 07.12.2026, a Zammad list stored with TICKET_SYSTEM zammad moves to Zammad's list."""
    cfg = alembic_config(migrated)
    command.downgrade(cfg, "0025_model_choice")
    engine = create_engine(owner_database_url(migrated))
    try:
        with engine.begin() as connection:
            # As the owner: the runtime role may not delete the history.
            for table in ("config.entries", "config.changes"):
                connection.execute(text(f"DELETE FROM {table}"))  # noqa: S608
            connection.execute(
                text(
                    "INSERT INTO config.entries (key, value) VALUES"
                    " ('ticket_system', 'zammad'), ('ticket_assignees', 'support-1=3,support-2=4')"
                )
            )
        command.upgrade(cfg, "head")
        with engine.begin() as connection:
            rows = connection.execute(text("SELECT key, value FROM config.entries")).all()
            entries: dict[str, str] = {str(row.key): str(row.value) for row in rows}
            changes = connection.execute(
                text("SELECT key, action, old_value, new_value FROM config.changes ORDER BY key")
            ).all()
            for table in ("config.entries", "config.changes"):
                connection.execute(text(f"DELETE FROM {table}"))  # noqa: S608
    finally:
        engine.dispose()
    assert entries == {
        "ticket_system": "zammad",
        "ticket_assignees_zammad": "support-1=3,support-2=4",
    }
    assert [tuple(change) for change in changes if change.key.startswith("ticket_assignees")] == [
        ("ticket_assignees", "reset", "support-1=3,support-2=4", ""),
        ("ticket_assignees_zammad", "set", "", "support-1=3,support-2=4"),
    ]
