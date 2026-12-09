"""Systems an admin connects on the page Pipelines (decision 0053).

Connecting: the template's credential and workflows go through n8n-connect into n8n, the
workflows are published, the app waits until the read pipeline answers and then reads one test
ticket. Disconnecting: unpublish and overwrite the credential without its secret values. The
credentials pass through once and are never stored or logged; the tables keep only the address,
the status and who changed it.
"""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal, Protocol, cast, get_args

from sqlalchemy import select

from app.connectors.catalog import (
    CONNECTED_AFTER,
    GMAIL_MOCK_SITE,
    GMAIL_SITE,
    INVOICE_FOLDER,
    TEMPLATES,
    InvalidConnectionError,
    Template,
    TemplateKind,
)
from app.connectors.connect_client import (
    ConnectService,
    ConnectServiceError,
    open_connect_service,
)
from app.connectors.errors import ConnectorError, NotFoundError
from app.connectors.models import Connection, ConnectionChange
from app.connectors.n8n_client import N8nReader
from app.connectors.systems import SourceSystem
from app.core.db import Database
from app.core.settings import Settings

ConnectionStatus = Literal["connected", "failed", "disconnected"]
_POLL_SECONDS: Final = 2.0


class UnknownTemplateError(LookupError):
    pass


class ConnectionNotOfferedError(Exception):
    """The connection is not offered, for example Jira while it is set in .env."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True, kw_only=True)
class FieldInfo:
    name: str
    label: str
    secret: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class TemplateInfo:
    system: str
    label: str
    site_label: str
    site_hint: str
    fields: tuple[FieldInfo, ...]
    # Why the template is not offered now, as a code; None if it is.
    unavailable: str | None
    # Connected through the provider's sign-in, not a form (Gmail, decision 0060).
    oauth: bool = False
    # The sites to choose from, as (site, label) (IMAP, decision 0061).
    site_options: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectionInfo:
    system: str
    site: str
    status: ConnectionStatus
    code: str | None
    changed_by: uuid.UUID | None
    changed_at: datetime


class PipelineProbe(Protocol):
    async def is_registered(self, system: SourceSystem) -> bool: ...

    async def read_test(self, system: SourceSystem, kind: TemplateKind, test_id: str) -> None: ...


class _N8nProbe:
    def __init__(self, reader: N8nReader) -> None:
        self._reader = reader

    async def is_registered(self, system: SourceSystem) -> bool:
        return await self._reader.is_registered(system)

    async def read_test(self, system: SourceSystem, kind: TemplateKind, test_id: str) -> None:
        """Reads one object of the kind (decision 0055)."""
        try:
            match kind:
                case "ticket":
                    await self._reader.get_ticket(system, test_id)
                case "crm":
                    await self._reader.get_contact(system, test_id)
                case "erp" | "accounting":
                    await self._reader.get_document(system, test_id)
                case "mail":
                    await self._reader.get_message(system, test_id)
        except NotFoundError:
            # The system answered: the test object only does not exist there.
            return


OpenConnect = Callable[[], AbstractAsyncContextManager[ConnectService]]
OpenProbe = Callable[[], AbstractAsyncContextManager[PipelineProbe]]


def _info(row: Connection) -> ConnectionInfo:
    return ConnectionInfo(
        system=row.system,
        site=row.site,
        status=cast("ConnectionStatus", row.status),
        code=row.code,
        changed_by=row.changed_by,
        changed_at=row.changed_at,
    )


class ConnectionService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        open_connect: OpenConnect | None = None,
        open_probe: OpenProbe | None = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        """`open_connect` and `open_probe` replace n8n-connect and n8n in tests."""
        self._db = db
        self._settings = settings
        self._open_connect = open_connect or (lambda: open_connect_service(settings))
        self._open_probe = open_probe or self._real_probe
        self._sleep = sleep

    @asynccontextmanager
    async def _real_probe(self) -> AsyncIterator[PipelineProbe]:
        # Imported here: the interface builds the client with the pipeline token.
        from app.connectors.interface import open_reader  # noqa: PLC0415

        async with open_reader(self._settings) as reader:
            yield _N8nProbe(cast("N8nReader", reader))

    def _unavailable(self, template: Template) -> str | None:
        if template.system == "jira" and self._settings.jira_site_url:
            return "configured_in_env"
        return None

    def catalog(self) -> list[TemplateInfo]:
        return [
            TemplateInfo(
                system=template.system,
                label=template.label,
                site_label=template.site_label,
                site_hint=template.site_hint,
                fields=tuple(
                    FieldInfo(name=f.name, label=f.label, secret=f.secret) for f in template.fields
                ),
                unavailable=self._unavailable(template),
                oauth=template.oauth,
                site_options=template.site_options,
            )
            for template in TEMPLATES.values()
        ]

    async def list_connections(self) -> list[ConnectionInfo]:
        async with self._db.transaction() as s:
            rows = await s.scalars(select(Connection).order_by(Connection.system))
            return [_info(row) for row in rows]

    async def available_systems(self) -> frozenset[str]:
        """Systems whose pipelines are set up now: the mock systems of the repo, Jira through
        JIRA_SITE_URL, and every system connected on the page Pipelines (decisions 0030, 0053).
        A failed connection counts as not available."""
        mocks = {system for system in get_args(SourceSystem) if system.startswith("mock-")}
        from_env = {"jira"} if self._settings.jira_site_url else set()
        async with self._db.transaction() as s:
            connected = set(
                await s.scalars(select(Connection.system).where(Connection.status == "connected"))
            )
        return frozenset(mocks | from_env | connected)

    def _template(self, system: str) -> Template:
        template = TEMPLATES.get(system)
        if template is None:
            raise UnknownTemplateError(system)
        return template

    async def connect(
        self, system: str, site: str, values: Mapping[str, str], actor: uuid.UUID | None
    ) -> ConnectionInfo:
        """Raises InvalidConnectionError or ConnectionNotOfferedError before anything is sent."""
        template = self._template(system)
        refused = self._unavailable(template) or ("oauth_only" if template.oauth else None)
        if refused is not None:
            raise ConnectionNotOfferedError(refused)
        site = template.check_site(site)
        checked = template.check_values(dict(values))
        workflows = template.render(site, self._settings.pipelines_dir, self._mail_extra(template))
        credential = template.credential(site, checked)
        status: ConnectionStatus
        try:
            async with self._open_connect() as connect:
                await connect.import_items([credential], workflows)
                await connect.publish(template.workflow_ids())
            status, code = await self._test(template)
        except ConnectServiceError as exc:
            status, code = "failed", exc.code
        return await self._save(template, site, "connect", status=status, code=code, actor=actor)

    def _mail_extra(self, template: Template) -> dict[str, str] | None:
        """For a mailbox (decision 0061): only mails from now on, and the folder of invoices as a
        JSON string's content, so its name cannot break the workflow."""
        if template.kind != "mail":
            return None
        label = json.dumps(self._settings.mailbox_invoice_label)[1:-1]
        return {CONNECTED_AFTER: str(int(time.time())), INVOICE_FOLDER: label}

    def gmail_site(self, site: str | None) -> str:
        """The Gmail API to connect: Google's, or the mock's for the tests. Raises
        InvalidConnectionError for any other."""
        return self._template("gmail").check_site(site or GMAIL_SITE)

    async def gmail_link(self, state: str, redirect_uri: str, site: str) -> str:
        """Google's sign-in for Gmail (decision 0060). Raises ConnectionNotOfferedError, for
        example `google_not_set_up` before google-key."""
        try:
            async with self._open_connect() as connect:
                return await connect.google_link(
                    state, redirect_uri, mock=self.gmail_site(site) == GMAIL_MOCK_SITE
                )
        except ConnectServiceError as exc:
            raise ConnectionNotOfferedError(exc.code) from None

    async def connect_gmail(
        self, code: str, redirect_uri: str, site: str, actor: uuid.UUID | None
    ) -> ConnectionInfo:
        """After the sign-in: n8n-connect exchanges the code and creates the credential; then the
        workflows follow as for any template. Only mails from now on are read."""
        template = self._template("gmail")
        site = self.gmail_site(site)
        after = str(int(time.time()))
        workflows = template.render(site, self._settings.pipelines_dir, {CONNECTED_AFTER: after})
        credential = {"id": template.credential_id, "name": template.credential_name}
        status: ConnectionStatus
        try:
            async with self._open_connect() as connect:
                await connect.google_connect(
                    code, redirect_uri, credential, mock=site == GMAIL_MOCK_SITE
                )
                await connect.import_items([], workflows)
                await connect.publish(template.workflow_ids())
            status, code_ = await self._test(template)
        except ConnectServiceError as exc:
            status, code_ = "failed", exc.code
        return await self._save(template, site, "connect", status=status, code=code_, actor=actor)

    async def _test(self, template: Template) -> tuple[ConnectionStatus, str | None]:
        """Waits until n8n serves the new workflows, then reads the test ticket."""
        async with self._open_probe() as probe:
            deadline = time.monotonic() + self._settings.connect_wait_seconds
            while not await probe.is_registered(template.system):
                if time.monotonic() >= deadline:
                    return "failed", "not_registered"
                await self._sleep(_POLL_SECONDS)
            try:
                await probe.read_test(template.system, template.kind, template.test_id)
            except ConnectorError:
                return "failed", "test_failed"
        return "connected", None

    async def disconnect(self, system: str, actor: uuid.UUID | None) -> ConnectionInfo:
        template = self._template(system)
        async with self._db.transaction() as s:
            row = await s.get(Connection, template.system)
            site = row.site if row is not None else template.placeholder
        status: ConnectionStatus = "disconnected"
        code: str | None = None
        try:
            async with self._open_connect() as connect:
                await connect.unpublish(template.workflow_ids())
                await connect.import_items([template.cleared_credential()], [])
        except ConnectServiceError as exc:
            status, code = "failed", exc.code
        return await self._save(template, site, "disconnect", status=status, code=code, actor=actor)

    async def _save(
        self,
        template: Template,
        site: str,
        action: Literal["connect", "disconnect"],
        *,
        status: ConnectionStatus,
        code: str | None,
        actor: uuid.UUID | None,
    ) -> ConnectionInfo:
        async with self._db.transaction() as s:
            row = await s.get(Connection, template.system, with_for_update=True)
            if row is None:
                row = Connection(system=template.system, site=site, status=status, code=code)
                s.add(row)
            row.site, row.status, row.code, row.changed_by = site, status, code, actor
            s.add(
                ConnectionChange(
                    system=template.system,
                    action=action,
                    site=site,
                    status=status,
                    code=code,
                    changed_by=actor,
                )
            )
            await s.flush()
            await s.refresh(row)
            return _info(row)


class ConnectionRecords:
    """Export per person (decision 0024): the connections this person made or ended."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def export_by_actor(self, user_id: uuid.UUID) -> list[dict[str, object]]:
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(ConnectionChange)
                .where(ConnectionChange.changed_by == user_id)
                .order_by(ConnectionChange.changed_at, ConnectionChange.id)
            )
            return [
                {
                    "system": row.system,
                    "action": row.action,
                    "site": row.site,
                    "status": row.status,
                    "code": row.code,
                    "changed_at": row.changed_at.isoformat(),
                }
                for row in rows
            ]


__all__ = [
    "ConnectionInfo",
    "ConnectionNotOfferedError",
    "ConnectionRecords",
    "ConnectionService",
    "FieldInfo",
    "InvalidConnectionError",
    "TemplateInfo",
    "UnknownTemplateError",
]
