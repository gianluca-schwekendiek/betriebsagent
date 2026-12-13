"""Database access: SQLAlchemy 2.1 (asyncio) with psycopg 3."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Final

from sqlalchemy import URL, ColumnElement, DateTime, MetaData, literal_column, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.settings import Settings

NAMING_CONVENTION: Final[dict[str, str]] = {
    # table_name, not column_0_label: the label would include the schema (ix_auth_sessions_...).
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def module_metadata(schema: str) -> MetaData:
    """MetaData for the tables of one module; every module owns its own Postgres schema."""
    return MetaData(schema=schema, naming_convention=NAMING_CONVENTION)


def day_start() -> ColumnElement[datetime]:
    """Midnight of the current day in Germany, as a point in time: the daily limits count from
    there (decision 0064)."""
    return literal_column(
        "(date_trunc('day', now() AT TIME ZONE 'Europe/Berlin') AT TIME ZONE 'Europe/Berlin')",
        type_=DateTime(timezone=True),
    )


def database_url(settings: Settings, *, database: str | None = None) -> URL:
    """The runtime role: reads and writes data, changes no schema."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=settings.db_user,
        password=settings.read_secret("app_db_password").get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=database or settings.db_name,
    )


def owner_database_url(settings: Settings, *, database: str | None = None) -> URL:
    """The owner of the schemas, only for migrations (Alembic and DBOS) and tests."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=settings.db_owner_user,
        password=settings.read_owner_secret("app_owner_db_password").get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=database or settings.db_name,
    )


class Database:
    """Holds the engine and session factory; created in the application lifespan."""

    def __init__(self, url: URL) -> None:
        # hide_parameters: errors must not contain stored values.
        self.engine: AsyncEngine = create_async_engine(
            url, pool_pre_ping=True, hide_parameters=True
        )
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """One transaction: commit on exit, rollback on exception."""
        async with self._sessions() as session, session.begin():
            yield session

    async def is_reachable(self) -> bool:
        try:
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except SQLAlchemyError, OSError:
            return False
        return True

    async def dispose(self) -> None:
        await self.engine.dispose()
