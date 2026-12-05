"""Alembic environment: one history for all modules, one Postgres schema per module."""

import asyncio

from alembic import context
from alembic.runtime.environment import NameFilterParentNames, NameFilterType
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import URL, pool
from sqlalchemy.dialects.postgresql.base import PGDialect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.db import owner_database_url
from app.core.settings import Settings
from migrations.target_metadata import MODULE_SCHEMAS, TARGET_METADATA

config = context.config


def include_name(
    name: str | None, type_: NameFilterType, _parent_names: NameFilterParentNames
) -> bool:
    # Only module schemas are reflected; DBOS (M3) and n8n (M2) objects are never touched.
    if type_ == "schema":
        return name in MODULE_SCHEMAS
    return True


def _run(connection: Connection) -> None:
    # Without this, reflection does not know the pgvector type and type comparison fails.
    dialect = connection.dialect
    if not isinstance(dialect, PGDialect):
        msg = "migrations need PostgreSQL"
        raise SystemExit(msg)
    dialect.ischema_names["vector"] = VECTOR
    context.configure(
        connection=connection,
        target_metadata=TARGET_METADATA,
        include_schemas=True,
        include_name=include_name,
        version_table_schema="public",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    url = config.attributes.get("sqlalchemy_url")
    if not isinstance(url, URL):
        # The owner of the schemas; the API's role may not change them (milestone 9).
        url = owner_database_url(Settings())
    engine = create_async_engine(url, poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    msg = "offline migrations are not supported"
    raise SystemExit(msg)
asyncio.run(_run_online())
