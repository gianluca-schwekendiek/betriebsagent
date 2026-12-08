"""Connecting systems on the page Pipelines (decision 0053), with n8n-connect and n8n replaced.

The real helper service and n8n run in the E2E test (test_connect_e2e.py).
"""

import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api.interface import create_app
from app.auth.interface import ROLE_ADMIN
from app.auth.service import AuthService
from app.connectors.connect_client import ConnectServiceError
from app.connectors.interface import PipelineError
from app.core.db import Database
from app.core.settings import Settings
from app.workflows.interface import (
    ConnectionNotOfferedError,
    ConnectionRecords,
    ConnectionService,
    InvalidConnectionError,
)
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.test_dashboard_api import Api

pytestmark = pytest.mark.anyio

SITE = "https://beispiel.atlassian.net"
TOKEN = "geheimes-token-" + uuid.uuid4().hex
VALUES = {"email": "admin@beispiel.test", "api_token": TOKEN}


class FakeConnect:
    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.calls: list[tuple[str, Any]] = []

    async def import_items(
        self, credentials: Sequence[dict[str, Any]], workflows: Sequence[dict[str, Any]]
    ) -> None:
        self.calls.append(("import", (list(credentials), list(workflows))))
        if self.fail:
            raise ConnectServiceError(self.fail)

    async def publish(self, ids: Sequence[str]) -> None:
        self.calls.append(("publish", list(ids)))

    async def unpublish(self, ids: Sequence[str]) -> None:
        self.calls.append(("unpublish", list(ids)))


class FakeProbe:
    def __init__(self, *, ready_after: int = 0, read_error: Exception | None = None) -> None:
        self.ready_after = ready_after
        self.read_error = read_error
        self.checks = 0
        self.tests: list[tuple[str, str]] = []
        self.kinds: list[str] = []

    async def is_registered(self, system: str) -> bool:
        del system
        self.checks += 1
        return self.checks > self.ready_after

    async def read_test(self, system: str, kind: str, test_id: str) -> None:
        self.tests.append((system, test_id))
        self.kinds.append(kind)
        if self.read_error is not None:
            raise self.read_error


def _service(
    database: Database,
    settings: Settings,
    connect: FakeConnect,
    probe: FakeProbe,
) -> ConnectionService:
    @asynccontextmanager
    async def open_connect() -> AsyncIterator[FakeConnect]:
        yield connect

    @asynccontextmanager
    async def open_probe() -> AsyncIterator[FakeProbe]:
        yield probe

    async def no_wait(_seconds: float) -> None:
        return None

    return ConnectionService(
        database,
        settings,
        open_connect=open_connect,
        open_probe=open_probe,
        sleep=no_wait,
    )


async def _all_text(database: Database) -> str:
    async with database.transaction() as s:
        rows = await s.execute(
            text(
                "SELECT c::text FROM connectors.connections c"
                " UNION ALL SELECT h::text FROM connectors.connection_changes h"
            )
        )
        return " ".join(row[0] for row in rows)


async def test_the_systems_that_are_set_up_follow_the_connections(
    database: Database, migrated: Settings
) -> None:
    """Approvals keep their ticket system while it is set up (decisions 0030, 0053)."""
    settings = migrated.model_copy(update={"jira_site_url": ""})
    service = _service(database, settings, FakeConnect(), FakeProbe())
    mocks = {"mock-crm", "mock-erp", "mock-accounting", "mock-tickets", "mock-mail"}
    assert mocks <= await service.available_systems()
    zammad = ("zammad", "http://mocks:8100/zammad", {"api_token": TOKEN})
    await service.connect(*zammad, uuid.uuid4())
    assert "zammad" in await service.available_systems()
    await service.disconnect("zammad", uuid.uuid4())
    assert "zammad" not in await service.available_systems()
    # A failed connection does not count.
    failing = _service(database, settings, FakeConnect(fail="n8n_cli_failed"), FakeProbe())
    assert (await failing.connect(*zammad, uuid.uuid4())).status == "failed"
    assert "zammad" not in await service.available_systems()
    from_env = _service(
        database, settings.model_copy(update={"jira_site_url": SITE}), FakeConnect(), FakeProbe()
    )
    assert "jira" in await from_env.available_systems()


async def test_a_system_is_connected_tested_and_disconnected(
    database: Database, migrated: Settings
) -> None:
    connect, probe = FakeConnect(), FakeProbe(ready_after=2)
    service = _service(database, migrated, connect, probe)
    admin = uuid.uuid4()

    info = await service.connect("jira", f" {SITE} ", VALUES, admin)
    assert (info.system, info.site, info.status, info.code) == ("jira", SITE, "connected", None)
    (kind, (credentials, workflows)), publish = connect.calls
    assert kind == "import"
    assert credentials[0]["data"]["apiToken"] == TOKEN
    assert [w["id"] for w in workflows] == [
        "ConnJiraRead0001",
        "ConnJiraWrite001",
        "ConnJiraMeta0001",
    ]
    assert publish == ("publish", ["ConnJiraRead0001", "ConnJiraWrite001", "ConnJiraMeta0001"])
    # It waited until the pipeline answered, then read the test ticket.
    assert (probe.checks, probe.tests) == (3, [("jira", "SCRUM-1")])
    # The credentials passed through and were not stored anywhere.
    stored = await _all_text(database)
    assert TOKEN not in stored
    assert "admin@beispiel.test" not in stored
    assert [c.status for c in await service.list_connections()] == ["connected"]

    connect.calls.clear()
    gone = await service.disconnect("jira", admin)
    assert (gone.status, gone.code) == ("disconnected", None)
    (unpublish, (kind, (cleared, none))) = connect.calls
    assert unpublish == ("unpublish", ["ConnJiraRead0001", "ConnJiraWrite001", "ConnJiraMeta0001"])
    assert (kind, none) == ("import", [])
    assert cleared[0]["data"]["apiToken"] == ""

    exported = await ConnectionRecords(database).export_by_actor(admin)
    assert [(e["system"], e["action"], e["status"]) for e in exported] == [
        ("jira", "connect", "connected"),
        ("jira", "disconnect", "disconnected"),
    ]


@pytest.mark.parametrize(
    ("connect", "probe", "code"),
    [
        (FakeConnect(fail="n8n_cli_failed"), FakeProbe(), "n8n_cli_failed"),
        (FakeConnect(), FakeProbe(ready_after=10_000), "not_registered"),
        (FakeConnect(), FakeProbe(read_error=PipelineError("upstream")), "test_failed"),
    ],
    ids=["helper fails", "never answers", "test fails"],
)
async def test_a_failed_connection_is_stored_with_its_code(
    database: Database, migrated: Settings, connect: FakeConnect, probe: FakeProbe, code: str
) -> None:
    settings = migrated.model_copy(update={"connect_wait_seconds": 0.0})
    info = await _service(database, settings, connect, probe).connect("jira", SITE, VALUES, None)
    assert (info.status, info.code) == ("failed", code)


async def test_wrong_values_and_jira_from_env_are_refused_before_anything_is_sent(
    database: Database, migrated: Settings
) -> None:
    connect = FakeConnect()
    service = _service(database, migrated, connect, FakeProbe())
    with pytest.raises(InvalidConnectionError, match="Adresse"):
        await service.connect("jira", "https://evil.example", VALUES, None)
    with pytest.raises(InvalidConnectionError, match="API-Token"):
        await service.connect("jira", SITE, {"email": "a@beispiel.test"}, None)
    configured = migrated.model_copy(update={"jira_site_url": SITE})
    in_env = _service(database, configured, connect, FakeProbe())
    # Only Jira comes from .env; Zammad, ERPNext, HubSpot and Lexware (0055) stay on offer.
    assert [(t.system, t.unavailable) for t in in_env.catalog()] == [
        ("jira", "configured_in_env"),
        ("zammad", None),
        ("erpnext", None),
        ("hubspot", None),
        ("lexware", None),
    ]
    with pytest.raises(ConnectionNotOfferedError):
        await in_env.connect("jira", SITE, VALUES, None)
    assert connect.calls == []


async def test_the_history_is_append_only_for_the_api(
    database: Database, migrated: Settings
) -> None:
    await _service(database, migrated, FakeConnect(), FakeProbe()).connect(
        "jira", SITE, VALUES, None
    )
    for statement in (
        "UPDATE connectors.connection_changes SET code = 'x'",
        "DELETE FROM connectors.connection_changes",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with database.transaction() as s:
                await s.execute(text(statement))


async def test_only_admins_connect_and_management_sees(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    app = create_app(
        settings=migrated,
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: FakeModel(),
    )
    connect = FakeConnect()
    async with app.router.lifespan_context(app):
        app.state.services.workflows.connections = _service(
            database, migrated, connect, FakeProbe()
        )
        api = Api(app, service)
        try:
            employee = await api.user("employee")
            management = await api.user("management", ("support", "finance"))
            admin = await api.user(ROLE_ADMIN)
            assert (await employee.get("/pipelines/templates")).status_code == 403
            templates = (await management.get("/pipelines/templates")).json()
            assert [(t["system"], t["may_connect"]) for t in templates] == [
                ("jira", False),
                ("zammad", False),
                ("erpnext", False),
                ("hubspot", False),
                ("lexware", False),
            ]
            assert [f["secret"] for f in templates[0]["fields"]] == [False, True]
            body = {"system": "jira", "site": SITE, "values": VALUES}
            denied = await management.http.post(
                "/api/pipelines/connections", json=body, headers=management.csrf
            )
            assert denied.status_code == 403
            # Without the CSRF token even an admin is refused.
            assert (
                await admin.http.post("/api/pipelines/connections", json=body)
            ).status_code == 403
            assert (await admin.get("/pipelines/templates")).json()[0]["may_connect"] is True
            made = await admin.http.post(
                "/api/pipelines/connections", json=body, headers=admin.csrf
            )
            assert made.status_code == 200
            assert made.json()["status"] == "connected"
            assert TOKEN not in made.text
            bad = {**body, "site": "https://evil.example"}
            refused = await admin.http.post(
                "/api/pipelines/connections", json=bad, headers=admin.csrf
            )
            assert refused.status_code == 422
            listed = (await management.get("/pipelines/connections")).json()
            assert [(c["system"], c["status"]) for c in listed] == [("jira", "connected")]
            gone = await admin.http.delete("/api/pipelines/connections/jira", headers=admin.csrf)
            assert gone.json()["status"] == "disconnected"
            unknown = await admin.http.delete("/api/pipelines/connections/nix", headers=admin.csrf)
            assert unknown.status_code == 404
        finally:
            for client in api.clients:
                await client.aclose()
