"""Reader and writer that call the n8n pipelines (contract: pipelines/README.md).

Reads are retried once if no connection could be established. Writes are never retried.
"""

import json
import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Literal

import httpx2
from pydantic import BaseModel, ConfigDict, ValidationError

from app.connectors.canonical import (
    MAX_FILE_BYTES,
    Article,
    CanonicalBase,
    Contact,
    Document,
    DocumentDraft,
    Message,
    MessageDraft,
    Ticket,
    TicketDraft,
    TicketUpdate,
)
from app.connectors.errors import (
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    PipelineError,
    WriteNotExecutedError,
    WriteOutcomeUnknownError,
)
from app.connectors.status import OK, observe, outcome_code
from app.connectors.systems import SourceSystem

log = logging.getLogger("app.connectors")

Direction = Literal["read", "write"]

# Raised before anything was sent.
_CONNECT_ERRORS = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)

# The largest answer a pipeline should give: one message with ten attachments of MAX_FILE_BYTES
# (the mock mailbox's limit) in base64, 4/3 of their size, plus its fields. A larger answer is a
# failure before it fills the memory.
MAX_RESPONSE_BYTES = 14 * MAX_FILE_BYTES


@dataclass(frozen=True, slots=True)
class _Reply:
    """A pipeline's answer, read completely and within MAX_RESPONSE_BYTES."""

    status_code: int
    content: bytes


class _Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[dict[str, Any]]


def _failure(direction: Direction, message: str) -> PipelineError:
    if direction == "write":
        return WriteOutcomeUnknownError(message)
    return PipelineError(message)


def _error_code(content: bytes) -> object:
    try:
        body = json.loads(content)
    except ValueError:
        return None
    return body.get("error") if isinstance(body, dict) else None


def _check_status(reply: _Reply, direction: Direction, target: str) -> None:
    status = reply.status_code
    if status == HTTPStatus.OK:
        return
    code = _error_code(reply.content)
    if status == HTTPStatus.NOT_FOUND and code == "not_found":
        raise NotFoundError(target)
    if status == HTTPStatus.BAD_REQUEST and code == "invalid_request":
        raise InvalidRequestError(target)
    message = f"{target}: HTTP {status}"
    # Wrong token, or a 404 without error code (webhook not registered): the workflow did not run.
    refused = status in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}
    unregistered = status == HTTPStatus.NOT_FOUND and code is None
    if direction == "write" and (refused or unregistered):
        raise WriteNotExecutedError(message)
    raise _failure(direction, message)


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _single[T: CanonicalBase](items: Sequence[T], direction: Direction) -> T:
    if len(items) != 1:
        raise _failure(direction, f"expected one object, got {len(items)}")
    return items[0]


class _N8nClient:
    """Expects a client with base URL, pipeline token and timeouts (see the interface)."""

    def __init__(self, http: httpx2.AsyncClient) -> None:
        self._http = http

    async def _call[T: CanonicalBase](
        self,
        direction: Direction,
        model: type[T],
        system: SourceSystem,
        op: str,
        params: Mapping[str, Any],
    ) -> list[T]:
        """One call; its outcome and duration go to the pipeline status (dashboard)."""
        started = time.monotonic()
        try:
            items = await self._call_pipeline(direction, model, system, op, params)
        except ConnectorError as exc:
            observe(system, direction, outcome_code(exc), _elapsed_ms(started))
            raise
        observe(system, direction, OK, _elapsed_ms(started))
        return items

    async def _call_pipeline[T: CanonicalBase](
        self,
        direction: Direction,
        model: type[T],
        system: SourceSystem,
        op: str,
        params: Mapping[str, Any],
    ) -> list[T]:
        target = f"{system}/{direction} {model.object_name}.{op}"
        body = {"object": model.object_name, "op": op, "params": params}
        reply = await self._post(f"/webhook/{system}/{direction}", body, direction, target)
        _check_status(reply, direction, target)
        try:
            envelope = _Envelope.model_validate_json(reply.content)
            items = [model.model_validate(item) for item in envelope.items]
        except ValidationError:
            # The validation error contains response data, so it must not be chained.
            raise _failure(direction, f"{target}: invalid response") from None
        if any(item.source_system != system for item in items):
            raise _failure(direction, f"{target}: wrong source system")
        return items

    async def _post(
        self, path: str, body: Mapping[str, Any], direction: Direction, target: str
    ) -> _Reply:
        try:
            try:
                return await self._send(path, body, direction, target)
            except _CONNECT_ERRORS:
                if direction == "write":
                    raise
                return await self._send(path, body, direction, target)
        except _CONNECT_ERRORS as exc:
            message = f"{target}: n8n not reachable ({type(exc).__name__})"
            error = WriteNotExecutedError if direction == "write" else PipelineError
            raise error(message) from None
        except httpx2.RequestError as exc:
            raise _failure(direction, f"{target}: {type(exc).__name__}") from None

    async def _send(
        self, path: str, body: Mapping[str, Any], direction: Direction, target: str
    ) -> _Reply:
        """Reads the answer only up to MAX_RESPONSE_BYTES, after decompression."""
        too_large = f"{target}: response larger than {MAX_RESPONSE_BYTES} bytes"
        async with self._http.stream("POST", path, json=body) as response:
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
                raise _failure(direction, too_large)
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content += chunk
                if len(content) > MAX_RESPONSE_BYTES:
                    raise _failure(direction, too_large)
            return _Reply(response.status_code, bytes(content))


class N8nReader(_N8nClient):
    async def is_registered(self, system: SourceSystem) -> bool:
        """Whether the read pipeline of a system answers (decision 0053). An empty request is
        refused as invalid before any system is called; not recorded in the pipeline status."""
        target = f"{system}/read probe"
        try:
            reply = await self._send(f"/webhook/{system}/read", {}, "read", target)
        except ConnectorError, httpx2.RequestError:
            return False
        code = _error_code(reply.content)
        return reply.status_code == HTTPStatus.BAD_REQUEST and code == "invalid_request"

    async def get_contact(self, system: SourceSystem, external_id: str) -> Contact:
        return await self._get(Contact, system, external_id)

    async def search_contacts(
        self, system: SourceSystem, query: str, limit: int = 10
    ) -> list[Contact]:
        params = {"query": query, "limit": limit}
        return await self._call("read", Contact, system, "search", params)

    async def get_article(self, system: SourceSystem, external_id: str) -> Article:
        return await self._get(Article, system, external_id)

    async def get_document(self, system: SourceSystem, external_id: str) -> Document:
        return await self._get(Document, system, external_id)

    async def search_documents(self, system: SourceSystem, number: str) -> list[Document]:
        return await self._call("read", Document, system, "search", {"number": number})

    async def get_message(self, system: SourceSystem, external_id: str) -> Message:
        return await self._get(Message, system, external_id)

    async def list_messages(
        self, system: SourceSystem, after: str | None = None, limit: int = 50
    ) -> list[Message]:
        params: dict[str, Any] = {"limit": limit}
        if after is not None:
            params["after"] = after
        return await self._call("read", Message, system, "list", params)

    async def get_ticket(self, system: SourceSystem, external_id: str) -> Ticket:
        return await self._get(Ticket, system, external_id)

    async def list_tickets(
        self, system: SourceSystem, after: str | None = None, limit: int = 50
    ) -> list[Ticket]:
        params: dict[str, Any] = {"limit": limit}
        if after is not None:
            params["after"] = after
        return await self._call("read", Ticket, system, "list", params)

    async def _get[T: CanonicalBase](
        self, model: type[T], system: SourceSystem, external_id: str
    ) -> T:
        items = await self._call("read", model, system, "get", {"id": external_id})
        return _single(items, "read")


class N8nWriter(_N8nClient):
    async def is_ready(self, system: SourceSystem) -> bool:
        """Whether the write pipeline is active. The empty request never reaches the system."""
        try:
            response = await self._http.post(f"/webhook/{system}/write", json={})
        except httpx2.RequestError:
            return False
        is_rejected = response.status_code == HTTPStatus.BAD_REQUEST
        return is_rejected and _error_code(response.content) == "invalid_request"

    async def create_ticket(self, system: SourceSystem, draft: TicketDraft) -> Ticket:
        return await self._write(Ticket, system, "create", None, draft.model_dump(mode="json"))

    async def comment_ticket(self, system: SourceSystem, external_id: str, text: str) -> Ticket:
        return await self._write(Ticket, system, "comment", external_id, {"text": text})

    async def update_ticket(
        self, system: SourceSystem, external_id: str, change: TicketUpdate
    ) -> Ticket:
        fields = change.model_dump(mode="json", exclude_unset=True)
        return await self._write(Ticket, system, "update", external_id, fields)

    async def create_document(self, system: SourceSystem, draft: DocumentDraft) -> Document:
        """Book an incoming invoice; the system files the original with it."""
        fields = draft.model_dump(mode="json", exclude={"type"})
        return await self._write(Document, system, "create", None, fields)

    async def create_message(self, system: SourceSystem, draft: MessageDraft) -> Message:
        """Create a draft in the mailbox; it is not sent."""
        return await self._write(Message, system, "create", None, draft.model_dump(mode="json"))

    async def send_message(self, system: SourceSystem, draft: MessageDraft) -> Message:
        """Send the mail; the pipeline returns it as filed in the sent folder."""
        return await self._write(Message, system, "send", None, draft.model_dump(mode="json"))

    async def _write[T: CanonicalBase](
        self,
        model: type[T],
        system: SourceSystem,
        op: str,
        external_id: str | None,
        fields: Mapping[str, Any],
    ) -> T:
        """Every write leaves exactly one log line, without content."""
        params = dict(fields) if external_id is None else {**fields, "id": external_id}
        object_id, outcome = external_id, "aborted"
        try:
            item = _single(await self._call("write", model, system, op, params), "write")
            object_id, outcome = item.external_id, "ok"
        except Exception as exc:
            outcome = type(exc).__name__
            raise
        finally:
            # %r keeps line breaks in IDs from forging log lines.
            log.info(
                "connector write system=%s op=%s external_id=%r outcome=%s",
                system,
                op,
                object_id,
                outcome,
            )
        return item
