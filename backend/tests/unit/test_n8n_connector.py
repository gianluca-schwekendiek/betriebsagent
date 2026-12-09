"""N8nReader and N8nWriter: requests, error mapping, retries, readiness and logging."""

import asyncio
import base64
import json
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any

import httpx2
import pytest

from app.connectors import n8n_client, status
from app.connectors.canonical import (
    MAX_FILE_BYTES,
    DocumentDraft,
    MessageDraft,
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
from app.connectors.n8n_client import N8nReader, N8nWriter
from app.connectors.status import disable_recording, enable_recording, flush_recording

pytestmark = pytest.mark.anyio

SECRET_TEXT = "content-that-must-not-leak"
DRAFT = TicketDraft(subject=SECRET_TEXT)
TICKET: dict[str, Any] = {
    "source_system": "mock-tickets",
    "external_id": "T-1",
    "synced_at": "2026-11-28T10:00:00Z",
    "subject": SECRET_TEXT,
    "description": "",
    "category": "general",
    "urgency": "normal",
    "status": "open",
    "contact_id": None,
    "assignee": None,
    "comments": [],
}


class Recorder:
    """Answers every request with the same response or error and records the requests."""

    def __init__(self, answer: Callable[[], httpx2.Response]) -> None:
        self.answer = answer
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.answer()

    @property
    def body(self) -> Any:
        return json.loads(self.requests[-1].content)


def _respond(status: int, body: object) -> Recorder:
    return Recorder(lambda: httpx2.Response(status, json=body))


def _fail(error: Exception) -> Recorder:
    def answer() -> httpx2.Response:
        raise error

    return Recorder(answer)


def _cancel() -> httpx2.Response:
    raise asyncio.CancelledError


def _connect_error() -> httpx2.Response:
    raise httpx2.ConnectError("x")


def _http(recorder: Recorder) -> httpx2.AsyncClient:
    transport = httpx2.MockTransport(recorder)
    return httpx2.AsyncClient(transport=transport, base_url="http://n8n:5678")


def _reader(recorder: Recorder) -> N8nReader:
    return N8nReader(_http(recorder))


def _writer(recorder: Recorder) -> N8nWriter:
    return N8nWriter(_http(recorder))


async def test_read_request_and_result() -> None:
    recorder = _respond(200, {"items": [TICKET]})
    ticket = await _reader(recorder).get_ticket("mock-tickets", "T-1")
    assert ticket.external_id == "T-1"
    (request,) = recorder.requests
    assert (request.method, request.url.path) == ("POST", "/webhook/mock-tickets/read")
    assert recorder.body == {"object": "ticket", "op": "get", "params": {"id": "T-1"}}


async def test_search_request_and_empty_result() -> None:
    recorder = _respond(200, {"items": []})
    assert await _reader(recorder).search_contacts("mock-crm", "a", limit=3) == []
    params = {"query": "a", "limit": 3}
    assert recorder.body == {"object": "contact", "op": "search", "params": params}


async def test_ticket_list_request() -> None:
    recorder = _respond(200, {"items": [TICKET]})
    tickets = await _reader(recorder).list_tickets("mock-tickets", "T-0", limit=2)
    assert [ticket.external_id for ticket in tickets] == ["T-1"]
    params = {"after": "T-0", "limit": 2}
    assert recorder.body == {"object": "ticket", "op": "list", "params": params}
    await _reader(recorder).list_tickets("mock-tickets")
    assert recorder.body["params"] == {"limit": 50}


async def test_write_requests() -> None:
    recorder = _respond(200, {"items": [TICKET]})
    connector = _writer(recorder)

    await connector.create_ticket("mock-tickets", DRAFT)
    assert recorder.requests[-1].url.path == "/webhook/mock-tickets/write"
    assert recorder.body["op"] == "create"
    assert recorder.body["params"] == DRAFT.model_dump()

    await connector.comment_ticket("mock-tickets", "T-1", "Hallo")
    assert recorder.body["params"] == {"id": "T-1", "text": "Hallo"}

    await connector.update_ticket("mock-tickets", "T-1", TicketUpdate(assignee=None))
    assert recorder.body["params"] == {"id": "T-1", "assignee": None}


DOCUMENT: dict[str, Any] = {
    "source_system": "mock-accounting",
    "external_id": "D-7001",
    "synced_at": "2026-12-03T10:00:00Z",
    "type": "incoming_invoice",
    "number": "RE-1",
    "status": "posted",
    "partner_id": "L-2003",
    "partner_vat_id": None,
    "reference": None,
    "date": "2026-11-20",
    "due_date": "2026-12-20",
    "currency": "EUR",
    "net_total": "1.00",
    "tax_total": "0.19",
    "gross_total": "1.19",
    "account": "6800",
    "file": "r.xml",
    "lines": [],
}
MESSAGE: dict[str, Any] = {
    "source_system": "mock-mail",
    "external_id": "M-8001",
    "synced_at": "2026-12-03T10:00:00Z",
    "status": "draft",
    "sender": "postfach@agent.beispiel.test",
    "recipients": ["a@b.test"],
    "cc": [],
    "subject": "Frage",
    "text": SECRET_TEXT,
    "created_at": "2026-12-03T10:00:00Z",
    "thread_id": "M-8001",
    "in_reply_to": None,
    "bulk": False,
    "labels": [],
    "attachments": [],
}


async def test_document_and_message_reads() -> None:
    recorder = _respond(200, {"items": [DOCUMENT]})
    found = await _reader(recorder).search_documents("mock-accounting", "RE-1")
    assert [document.external_id for document in found] == ["D-7001"]
    assert recorder.body == {"object": "document", "op": "search", "params": {"number": "RE-1"}}
    recorder = _respond(200, {"items": [MESSAGE]})
    await _reader(recorder).list_messages("mock-mail", "M-8000", limit=5)
    params = {"after": "M-8000", "limit": 5}
    assert recorder.body == {"object": "message", "op": "list", "params": params}
    assert (await _reader(recorder).get_message("mock-mail", "M-8001")).subject == "Frage"
    assert recorder.body == {"object": "message", "op": "get", "params": {"id": "M-8001"}}


async def test_booking_and_draft_requests() -> None:
    recorder = _respond(200, {"items": [DOCUMENT]})
    draft = DocumentDraft.model_validate(
        {k: DOCUMENT[k] for k in ("number", "partner_id", "reference", "date", "due_date")}
        | {k: DOCUMENT[k] for k in ("currency", "net_total", "tax_total", "gross_total")}
        | {
            "account": "6800",
            "lines": [],
            "file": {"name": "r.xml", "media_type": "a/b", "content": b"x"},
        }
    )
    booked = await _writer(recorder).create_document("mock-accounting", draft)
    assert booked.external_id == "D-7001"
    assert recorder.requests[-1].url.path == "/webhook/mock-accounting/write"
    assert recorder.body["object"] == "document"
    assert recorder.body["op"] == "create"
    assert recorder.body["params"]["file"] == {
        "name": "r.xml",
        "media_type": "a/b",
        "content": "eA==",
    }
    assert "type" not in recorder.body["params"]

    recorder = _respond(200, {"items": [MESSAGE]})
    message = MessageDraft(recipients=("a@b.test",), subject="Frage", text=SECRET_TEXT)
    await _writer(recorder).create_message("mock-mail", message)
    params = {
        "recipients": ["a@b.test"],
        "cc": [],
        "subject": "Frage",
        "text": SECRET_TEXT,
        "in_reply_to": None,
    }
    assert recorder.body == {"object": "message", "op": "create", "params": params}


async def test_send_request() -> None:
    """Sending uses its own operation; the answer is the mail as filed in `sent`."""
    recorder = _respond(200, {"items": [MESSAGE | {"status": "sent"}]})
    message = MessageDraft(
        recipients=("a@b.test", "c@d.test"),
        cc=("e@f.test",),
        subject="Re: Frage",
        text=SECRET_TEXT,
        in_reply_to="M-8001",
    )
    sent = await _writer(recorder).send_message("mock-mail", message)
    assert sent.status == "sent"
    assert recorder.requests[-1].url.path == "/webhook/mock-mail/write"
    assert recorder.body == {
        "object": "message",
        "op": "send",
        "params": {
            "recipients": ["a@b.test", "c@d.test"],
            "cc": ["e@f.test"],
            "subject": "Re: Frage",
            "text": SECRET_TEXT,
            "in_reply_to": "M-8001",
        },
    }


@pytest.mark.parametrize(
    ("status", "body", "read_error", "write_error"),
    [
        (404, {"error": "not_found"}, NotFoundError, NotFoundError),
        (404, {"message": "webhook not registered"}, PipelineError, WriteNotExecutedError),
        (404, {"error": "other"}, PipelineError, WriteOutcomeUnknownError),
        (400, {"error": "invalid_request"}, InvalidRequestError, InvalidRequestError),
        (400, {"error": "other"}, PipelineError, WriteOutcomeUnknownError),
        (401, "unauthorized", PipelineError, WriteNotExecutedError),
        (403, "forbidden", PipelineError, WriteNotExecutedError),
        (202, {"items": [TICKET]}, PipelineError, WriteOutcomeUnknownError),
        (204, None, PipelineError, WriteOutcomeUnknownError),
        (302, {}, PipelineError, WriteOutcomeUnknownError),
        (408, {}, PipelineError, WriteOutcomeUnknownError),
        (409, {}, PipelineError, WriteOutcomeUnknownError),
        (429, {}, PipelineError, WriteOutcomeUnknownError),
        (500, {"message": SECRET_TEXT}, PipelineError, WriteOutcomeUnknownError),
        (502, {"error": "upstream_error"}, PipelineError, WriteOutcomeUnknownError),
        (200, {"items": []}, PipelineError, WriteOutcomeUnknownError),
        (200, {"items": [TICKET, TICKET]}, PipelineError, WriteOutcomeUnknownError),
        (200, {"items": [TICKET | {"x": 1}]}, PipelineError, WriteOutcomeUnknownError),
        (
            200,
            {"items": [TICKET | {"source_system": "jira"}]},
            PipelineError,
            WriteOutcomeUnknownError,
        ),
        (200, [], PipelineError, WriteOutcomeUnknownError),
    ],
)
async def test_responses_map_to_errors_without_content(
    status: int,
    body: object,
    read_error: type[ConnectorError],
    write_error: type[ConnectorError],
) -> None:
    recorder = _respond(status, body)
    with pytest.raises(ConnectorError) as read:
        await _reader(recorder).get_ticket("mock-tickets", "T-1")
    with pytest.raises(ConnectorError) as write:
        await _writer(recorder).create_ticket("mock-tickets", DRAFT)
    assert (read.type, write.type) == (read_error, write_error)
    assert SECRET_TEXT not in f"{read.value} {write.value}"
    assert read.value.__cause__ is None
    assert write.value.__cause__ is None
    assert len(recorder.requests) == 2


async def test_non_json_response_is_a_pipeline_error() -> None:
    recorder = Recorder(lambda: httpx2.Response(200, text="<html>"))
    with pytest.raises(PipelineError):
        await _reader(recorder).get_ticket("mock-tickets", "T-1")


async def _chunks(size: int) -> AsyncIterator[bytes]:
    """A body without Content-Length, as a pipeline might stream it."""
    for _ in range(size // 10):
        yield b'"' + SECRET_TEXT[:8].encode() + b'"'


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(lambda: httpx2.Response(200, content=_chunks(400)), id="streamed"),
        pytest.param(
            lambda: httpx2.Response(200, headers={"Content-Length": "400"}, content=b"x"),
            id="declared",
        ),
    ],
)
async def test_an_answer_above_the_limit_is_a_failure_without_content(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[], httpx2.Response]
) -> None:
    monkeypatch.setattr(n8n_client, "MAX_RESPONSE_BYTES", 100)
    with pytest.raises(ConnectorError) as read:
        await _reader(Recorder(answer)).get_ticket("mock-tickets", "T-1")
    with pytest.raises(ConnectorError) as write:
        await _writer(Recorder(answer)).create_ticket("mock-tickets", DRAFT)

    # The write may have happened: its outcome is unknown, as with any broken answer.
    assert (read.type, write.type) == (PipelineError, WriteOutcomeUnknownError)
    assert "larger than 100 bytes" in str(read.value)
    assert SECRET_TEXT[:8] not in f"{read.value} {write.value}"


async def test_an_answer_at_the_limit_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    body = json.dumps({"items": [TICKET]}).encode()
    monkeypatch.setattr(n8n_client, "MAX_RESPONSE_BYTES", len(body))
    recorder = Recorder(lambda: httpx2.Response(200, content=body))

    ticket = await _reader(recorder).get_ticket("mock-tickets", "T-1")

    assert ticket.external_id == "T-1"


def test_the_limit_holds_a_message_with_ten_full_attachments() -> None:
    attachments = 10 * len(base64.b64encode(bytes(MAX_FILE_BYTES)))
    assert attachments < n8n_client.MAX_RESPONSE_BYTES


@pytest.mark.parametrize(
    ("error", "read_calls", "write_error"),
    [
        (httpx2.ConnectError("x"), 2, WriteNotExecutedError),
        (httpx2.ConnectTimeout("x"), 2, WriteNotExecutedError),
        (httpx2.PoolTimeout("x"), 2, WriteNotExecutedError),
        (httpx2.WriteTimeout("x"), 1, WriteOutcomeUnknownError),
        (httpx2.ReadTimeout("x"), 1, WriteOutcomeUnknownError),
        (httpx2.RemoteProtocolError("x"), 1, WriteOutcomeUnknownError),
    ],
)
async def test_only_reads_are_retried_and_only_without_connection(
    error: Exception, read_calls: int, write_error: type[ConnectorError]
) -> None:
    reads = _fail(error)
    with pytest.raises(PipelineError) as read:
        await _reader(reads).get_ticket("mock-tickets", "T-1")
    assert read.type is PipelineError
    assert len(reads.requests) == read_calls

    writes = _fail(error)
    with pytest.raises(PipelineError) as write:
        await _writer(writes).create_ticket("mock-tickets", DRAFT)
    assert write.type is write_error
    assert len(writes.requests) == 1


async def test_cancelled_write_is_sent_once_and_not_converted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.connectors")
    recorder = Recorder(_cancel)
    with pytest.raises(asyncio.CancelledError):
        await _writer(recorder).create_ticket("mock-tickets", DRAFT)
    assert len(recorder.requests) == 1
    assert caplog.records[-1].getMessage().endswith("outcome=aborted")


@pytest.mark.parametrize(
    ("answer", "ready"),
    [
        (lambda: httpx2.Response(400, json={"error": "invalid_request"}), True),
        (lambda: httpx2.Response(400, json={"error": "other"}), False),
        (lambda: httpx2.Response(404, json={"message": "webhook not registered"}), False),
        (lambda: httpx2.Response(403, json="forbidden"), False),
        (lambda: httpx2.Response(200, json={"items": []}), False),
        (lambda: httpx2.Response(502, json={"error": "upstream_error"}), False),
        (_connect_error, False),
    ],
)
async def test_readiness_sends_one_empty_request(
    answer: Callable[[], httpx2.Response], ready: bool, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.connectors")
    recorder = Recorder(answer)
    assert await _writer(recorder).is_ready("mock-tickets") is ready
    (request,) = recorder.requests
    assert (request.url.path, recorder.body) == ("/webhook/mock-tickets/write", {})
    assert not [record for record in caplog.records if record.name == "app.connectors"]


async def test_each_write_leaves_one_log_line_without_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.connectors")
    await _writer(_respond(200, {"items": [TICKET]})).create_ticket("mock-tickets", DRAFT)
    with pytest.raises(WriteOutcomeUnknownError):
        await _writer(_respond(502, {})).comment_ticket("mock-tickets", "T\n2", SECRET_TEXT)
    await _reader(_respond(200, {"items": [TICKET]})).get_ticket("mock-tickets", "T-1")
    lines = [r.getMessage() for r in caplog.records if r.name == "app.connectors"]
    prefix = "connector write system=mock-tickets"
    assert lines == [
        f"{prefix} op=create external_id='T-1' outcome=ok",
        f"{prefix} op=comment external_id='T\\n2' outcome=WriteOutcomeUnknownError",
    ]


# ----- pipeline status (dashboard) ----------------------------------------------------


class Seen:
    """Records what the connector reports, as the status store of the app would."""

    def __init__(self, *, broken: bool = False) -> None:
        self.broken = broken
        self.calls: list[tuple[str, str, str]] = []

    async def record(self, system: str, direction: str, code: str, duration_ms: int) -> None:
        assert duration_ms >= 0
        if self.broken:
            raise RuntimeError("database gone")
        self.calls.append((system, direction, code))


@pytest.fixture
def seen() -> Iterator[Seen]:
    recorder = Seen()
    enable_recording(recorder)
    yield recorder
    disable_recording()


async def test_every_call_reports_its_outcome_without_content(seen: Seen) -> None:
    await _reader(_respond(200, {"items": [TICKET]})).get_ticket("mock-tickets", "T-1")
    with pytest.raises(NotFoundError):
        await _reader(_respond(404, {"error": "not_found"})).get_ticket("mock-tickets", "T-2")
    with pytest.raises(InvalidRequestError):
        await _reader(_respond(400, {"error": "invalid_request"})).get_ticket("mock-crm", "x")
    with pytest.raises(PipelineError):
        await _reader(_respond(500, {})).get_ticket("mock-tickets", "T-3")
    with pytest.raises(WriteOutcomeUnknownError):
        await _writer(_respond(500, {})).create_ticket("mock-tickets", DRAFT)
    with pytest.raises(WriteNotExecutedError):
        await _writer(_fail(httpx2.ConnectError("x"))).create_ticket("jira", DRAFT)
    await flush_recording()
    assert seen.calls == [
        ("mock-tickets", "read", "ok"),
        ("mock-tickets", "read", "not_found"),
        ("mock-crm", "read", "invalid_request"),
        ("mock-tickets", "read", "pipeline_error"),
        ("mock-tickets", "write", "outcome_unknown"),
        ("jira", "write", "not_executed"),
    ]
    assert SECRET_TEXT not in repr(seen.calls)


async def test_a_cancelled_call_reports_nothing(seen: Seen) -> None:
    with pytest.raises(asyncio.CancelledError):
        await _reader(Recorder(_cancel)).get_ticket("mock-tickets", "T-1")
    await flush_recording()
    assert seen.calls == []


async def test_a_broken_status_store_does_not_change_the_outcome() -> None:
    enable_recording(Seen(broken=True))
    try:
        ticket = await _reader(_respond(200, {"items": [TICKET]})).get_ticket("mock-tickets", "T-1")
        assert ticket.external_id == "T-1"
        with pytest.raises(NotFoundError):
            await _reader(_respond(404, {"error": "not_found"})).get_ticket("mock-tickets", "T-2")
        await flush_recording()
    finally:
        disable_recording()


class SlowStore:
    async def record(self, system: str, direction: str, code: str, duration_ms: int) -> None:
        del system, direction, code, duration_ms
        await asyncio.sleep(60)


async def test_a_slow_status_store_never_delays_a_write(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "_RECORD_SECONDS", 0.05)
    enable_recording(SlowStore())
    try:
        started = asyncio.get_running_loop().time()
        ticket = await _writer(_respond(200, {"items": [TICKET]})).create_ticket(
            "mock-tickets", DRAFT
        )
        assert ticket.external_id == "T-1"
        assert asyncio.get_running_loop().time() - started < 0.05
        # The recording gives up on its own, without an error for the caller.
        await flush_recording()
    finally:
        disable_recording()
