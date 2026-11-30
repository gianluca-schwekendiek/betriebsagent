"""DBOS configuration and migration. This is the only file in `app` that imports dbos."""

import os
from typing import Final

from dbos import DBOS, DBOSConfig, DBOSPortableJSONSerializer

from app.core.db import database_url
from app.core.settings import Settings

APP_NAME: Final = "business-agent"
EXECUTOR_ID: Final = "api"
# Increase for every incompatible change to a workflow. DBOS recovers unfinished workflows only
# with the version they started on.
APPLICATION_VERSION: Final = "1"

# These variables would override the configuration below or connect to DBOS services.
_FORBIDDEN_ENV_PREFIX: Final = "DBOS__"


class EngineConfigurationError(RuntimeError):
    """The environment would change the engine configuration."""


def system_database_url(settings: Settings) -> str:
    """URL with password; never log it. DBOS would fall back to SQLite without a URL."""
    url = database_url(settings, database=settings.workflow_db_name)
    return url.render_as_string(hide_password=False)


def dbos_config(settings: Settings) -> DBOSConfig:
    forbidden = sorted(name for name in os.environ if name.startswith(_FORBIDDEN_ENV_PREFIX))
    if forbidden:
        raise EngineConfigurationError(", ".join(forbidden))
    return {
        "name": APP_NAME,
        "executor_id": EXECUTOR_ID,
        "application_version": APPLICATION_VERSION,
        "system_database_url": system_database_url(settings),
        "sys_db_pool_size": settings.workflow_db_pool_size,
        # JSON instead of pickle: only IDs and result codes are stored.
        "serializer": DBOSPortableJSONSerializer(),
        # Migrations run before the API starts; launch fails if the schema is missing or too old.
        "run_migrations": False,
        "enable_otlp": False,
        "log_level": "WARNING",
    }


def migrate_system_database(settings: Settings) -> None:
    """Create or update the DBOS schema. DBOS manages it with its own migrations, not Alembic."""
    # Without application_role: with it, DBOS would log the URL.
    DBOS.migrate(system_database_url(settings))
