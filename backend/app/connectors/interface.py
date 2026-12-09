"""Public interface of the connectors module.

Reading and writing are separate. Only app/workflows/execution.py may call `open_writer`, after an
approval; Ruff (TID251) and import-linter check this.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final, Protocol

import httpx2

from app.connectors.canonical import (
    MAX_FILE_BYTES,
    Address,
    Appointment,
    Article,
    Attachment,
    BookingLine,
    CanonicalBase,
    Contact,
    Document,
    DocumentDraft,
    DocumentLine,
    FileUpload,
    Message,
    MessageDraft,
    Task,
    Ticket,
    TicketComment,
    TicketDraft,
    TicketUpdate,
)
from app.connectors.connections import (
    ConnectionInfo,
    ConnectionNotOfferedError,
    ConnectionRecords,
    ConnectionService,
    FieldInfo,
    InvalidConnectionError,
    TemplateInfo,
    UnknownTemplateError,
)
from app.connectors.errors import (
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    PipelineError,
    WriteNotExecutedError,
    WriteOutcomeUnknownError,
)
from app.connectors.n8n_client import N8nReader, N8nWriter
from app.connectors.status import (
    PipelineInfo,
    PipelineStatusStore,
    disable_recording,
    enable_recording,
    flush_recording,
)
from app.connectors.systems import SourceSystem
from app.core.settings import Settings

CONNECT_TIMEOUT_SECONDS: Final = 5.0


class SystemReader(Protocol):
    async def get_contact(self, system: SourceSystem, external_id: str) -> Contact: ...

    async def search_contacts(
        self, system: SourceSystem, query: str, limit: int = 10
    ) -> list[Contact]: ...

    async def get_article(self, system: SourceSystem, external_id: str) -> Article: ...

    async def get_document(self, system: SourceSystem, external_id: str) -> Document: ...

    async def search_documents(self, system: SourceSystem, number: str) -> list[Document]:
        """All documents with exactly this number (several are possible)."""
        ...

    async def get_message(self, system: SourceSystem, external_id: str) -> Message:
        """One message with the contents of its attachments."""
        ...

    async def list_messages(
        self, system: SourceSystem, after: str | None = None, limit: int = 50
    ) -> list[Message]:
        """One page of received messages after the given number, without attachment contents."""
        ...

    async def get_ticket(self, system: SourceSystem, external_id: str) -> Ticket: ...

    async def list_tickets(
        self, system: SourceSystem, after: str | None = None, limit: int = 50
    ) -> list[Ticket]:
        """One page of all tickets in the order of their numbers, after the given number."""
        ...


class SystemWriter(Protocol):
    """Changes external systems. Every call is sent at most once and never retried."""

    async def is_ready(self, system: SourceSystem) -> bool: ...

    async def create_ticket(self, system: SourceSystem, draft: TicketDraft) -> Ticket: ...

    async def comment_ticket(self, system: SourceSystem, external_id: str, text: str) -> Ticket: ...

    async def update_ticket(
        self, system: SourceSystem, external_id: str, change: TicketUpdate
    ) -> Ticket: ...

    async def create_document(self, system: SourceSystem, draft: DocumentDraft) -> Document: ...

    async def create_message(self, system: SourceSystem, draft: MessageDraft) -> Message:
        """Files the mail as a draft in the mailbox; nothing is sent."""
        ...

    async def send_message(self, system: SourceSystem, draft: MessageDraft) -> Message:
        """Sends the mail; with `in_reply_to` as an answer in that conversation (decision 0060)."""
        ...


@asynccontextmanager
async def _http_client(settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    token = settings.read_secret("n8n_webhook_token").get_secret_value()
    async with httpx2.AsyncClient(
        base_url=settings.n8n_base_url,
        headers={"X-Pipeline-Token": token},
        timeout=httpx2.Timeout(settings.connector_timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS),
        # No proxy settings from the environment: the token stays inside the compose network.
        trust_env=False,
    ) as http:
        yield http


@asynccontextmanager
async def open_reader(settings: Settings) -> AsyncIterator[SystemReader]:
    """Open a read-only connector and close its connections at the end."""
    async with _http_client(settings) as http:
        yield N8nReader(http)


@asynccontextmanager
async def open_writer(settings: Settings) -> AsyncIterator[SystemWriter]:
    """Open a writing connector. Only for the execution of approved actions."""
    async with _http_client(settings) as http:
        yield N8nWriter(http)


__all__ = [
    "MAX_FILE_BYTES",
    "Address",
    "Appointment",
    "Article",
    "Attachment",
    "BookingLine",
    "CanonicalBase",
    "ConnectionInfo",
    "ConnectionNotOfferedError",
    "ConnectionRecords",
    "ConnectionService",
    "ConnectorError",
    "Contact",
    "Document",
    "DocumentDraft",
    "DocumentLine",
    "FieldInfo",
    "FileUpload",
    "InvalidConnectionError",
    "InvalidRequestError",
    "Message",
    "MessageDraft",
    "NotFoundError",
    "PipelineError",
    "PipelineInfo",
    "PipelineStatusStore",
    "SourceSystem",
    "SystemReader",
    "SystemWriter",
    "Task",
    "TemplateInfo",
    "Ticket",
    "TicketComment",
    "TicketDraft",
    "TicketUpdate",
    "UnknownTemplateError",
    "WriteNotExecutedError",
    "WriteOutcomeUnknownError",
    "disable_recording",
    "enable_recording",
    "flush_recording",
    "open_reader",
    "open_writer",
]
