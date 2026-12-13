"""Integration tests against the Postgres test database (business_agent_test)."""

import os
from collections.abc import AsyncIterator

import httpx2
import pytest
from alembic import command
from sqlalchemy import text

from app.api.interface import create_app
from app.auth.service import AuthService
from app.core.db import Database, database_url, owner_database_url
from app.core.settings import Settings
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.helpers import ORIGIN, alembic_config


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        app_env="test",
        app_public_origin=ORIGIN,
        db_name=os.environ.get("DB_NAME_TEST", "business_agent_test"),
        knowledge_sync_enabled=False,
        # All tests of a run share one day: only the tests of the limits switch them on (0064).
        agent_requests_per_person_day=None,
        agent_requests_per_sender_day=None,
        phone_calls_per_number_day=None,
        invoice_uploads_per_person_day=None,
        article_versions_per_person_day=None,
    )


@pytest.fixture(scope="session")
def migrated(settings: Settings) -> Settings:
    cfg = alembic_config(settings)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return settings


@pytest.fixture
async def database(migrated: Settings) -> AsyncIterator[Database]:
    # Never audit.case_events: it is append-only, so tests use their own case IDs. TRUNCATE is the
    # owner's right (milestone 9); the tests themselves run as app, like the API.
    owner = Database(owner_database_url(migrated))
    async with owner.transaction() as s:
        await s.execute(
            text(
                "TRUNCATE auth.sessions, auth.recovery_codes, auth.user_roles,"
                " auth.user_areas, auth.users, approvals.executions, approvals.approvals,"
                " workflows.invoices, workflows.mailbox_state, workflows.mail_cases,"
                " workflows.cases,"
                " privacy.retention_runs, privacy.erasure_jobs,"
                " knowledge.chunk_embeddings, knowledge.chunks, knowledge.documents,"
                " knowledge.sync_state, knowledge.article_versions, knowledge.articles,"
                " knowledge.mail_exclusions,"
                " channels.messages, channels.conversations,"
                " channels.slack_links, channels.slack_link_codes, channels.phone_calls,"
                " connectors.pipeline_status, connectors.connections,"
                " connectors.connection_changes,"
                " benchmark.results, benchmark.runs,"
                " config.entries, config.changes, dashboard.user_layouts, dashboard.role_defaults"
            )
        )
    await owner.dispose()
    db = Database(database_url(migrated))
    yield db
    await db.dispose()


@pytest.fixture
async def owner_database(migrated: Settings) -> AsyncIterator[Database]:
    """The owner of the schemas (milestone 9), for what the API's role may not do."""
    db = Database(owner_database_url(migrated))
    yield db
    await db.dispose()


@pytest.fixture
def service(database: Database, migrated: Settings) -> AuthService:
    return AuthService(database, migrated)


@pytest.fixture
async def client(migrated: Settings, database: Database) -> AsyncIterator[httpx2.AsyncClient]:
    app = create_app(
        settings=migrated,
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: FakeModel(),
    )
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as http:
            yield http
