"""Public interface of the connectors module.

Write methods change external systems. Until milestone 3 they are reachable only from the
human-run CLI (`python -m app.connectors.cli … --confirm`); an import-linter contract keeps other
modules away from this module. From milestone 3 on, writes run only via approvals (decision 0019).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final, Protocol

import httpx2

from app.connectors.canonical import (
    Address,
    Appointment,
    Article,
    CanonicalBase,
    Contact,
    Document,
    DocumentLine,
    Task,
    Ticket,
    TicketComment,
    TicketDraft,
    TicketUpdate,
)
from app.connectors.errors import (
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    PipelineError,
    WriteOutcomeUnknownError,
)
from app.connectors.n8n_client import N8nConnector
from app.connectors.systems import SourceSystem
from app.core.settings import Settings

CONNECT_TIMEOUT_SECONDS: Final = 5.0


class SystemConnector(Protocol):
    async def get_contact(self, system: SourceSystem, external_id: str) -> Contact: ...

    async def search_contacts(
        self, system: SourceSystem, query: str, limit: int = 10
    ) -> list[Contact]: ...

    async def get_article(self, system: SourceSystem, external_id: str) -> Article: ...

    async def get_document(self, system: SourceSystem, external_id: str) -> Document: ...

    async def get_ticket(self, system: SourceSystem, external_id: str) -> Ticket: ...

    # Write methods (restricted, see module docstring).

    async def create_ticket(self, system: SourceSystem, draft: TicketDraft) -> Ticket: ...

    async def comment_ticket(self, system: SourceSystem, external_id: str, text: str) -> Ticket: ...

    async def update_ticket(
        self, system: SourceSystem, external_id: str, change: TicketUpdate
    ) -> Ticket: ...


@asynccontextmanager
async def open_connector(settings: Settings) -> AsyncIterator[SystemConnector]:
    """Open a connector and close its connections at the end."""
    token = settings.read_secret("n8n_webhook_token").get_secret_value()
    async with httpx2.AsyncClient(
        base_url=settings.n8n_base_url,
        headers={"X-Pipeline-Token": token},
        timeout=httpx2.Timeout(settings.connector_timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS),
        # No proxy settings from the environment: the token stays inside the compose network.
        trust_env=False,
    ) as http:
        yield N8nConnector(http)


__all__ = [
    "Address",
    "Appointment",
    "Article",
    "CanonicalBase",
    "ConnectorError",
    "Contact",
    "Document",
    "DocumentLine",
    "InvalidRequestError",
    "NotFoundError",
    "PipelineError",
    "SourceSystem",
    "SystemConnector",
    "Task",
    "Ticket",
    "TicketComment",
    "TicketDraft",
    "TicketUpdate",
    "WriteOutcomeUnknownError",
    "open_connector",
]
