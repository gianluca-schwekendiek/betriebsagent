"""N8nConnector: request format, error mapping, retries and logging (no n8n needed)."""

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.connectors.canonical import TicketDraft, TicketUpdate
from app.connectors.errors import (
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    PipelineError,
    WriteOutcomeUnknownError,
)
from app.connectors.n8n_client import N8nConnector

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


def _connector(recorder: Recorder) -> N8nConnector:
    transport = httpx2.MockTransport(recorder)
    return N8nConnector(httpx2.AsyncClient(transport=transport, base_url="http://n8n:5678"))


async def test_read_request_and_result() -> None:
    recorder = _respond(200, {"items": [TICKET]})
    ticket = await _connector(recorder).get_ticket("mock-tickets", "T-1")
    assert ticket.external_id == "T-1"
    (request,) = recorder.requests
    assert (request.method, request.url.path) == ("POST", "/webhook/mock-tickets/read")
    assert recorder.body == {"object": "ticket", "op": "get", "params": {"id": "T-1"}}


async def test_search_request_and_empty_result() -> None:
    recorder = _respond(200, {"items": []})
    assert await _connector(recorder).search_contacts("mock-crm", "a", limit=3) == []
    params = {"query": "a", "limit": 3}
    assert recorder.body == {"object": "contact", "op": "search", "params": params}


async def test_write_requests() -> None:
    recorder = _respond(200, {"items": [TICKET]})
    connector = _connector(recorder)

    await connector.create_ticket("mock-tickets", DRAFT)
    assert recorder.requests[-1].url.path == "/webhook/mock-tickets/write"
    assert recorder.body["op"] == "create"
    assert recorder.body["params"] == DRAFT.model_dump()

    await connector.comment_ticket("mock-tickets", "T-1", "Hallo")
    assert recorder.body["params"] == {"id": "T-1", "text": "Hallo"}

    await connector.update_ticket("mock-tickets", "T-1", TicketUpdate(assignee=None))
    assert recorder.body["params"] == {"id": "T-1", "assignee": None}


@pytest.mark.parametrize(
    ("status", "body", "read_error", "write_error"),
    [
        (404, {"error": "not_found"}, NotFoundError, NotFoundError),
        (404, {"message": "webhook not registered"}, PipelineError, PipelineError),
        (400, {"error": "invalid_request"}, InvalidRequestError, InvalidRequestError),
        (403, "forbidden", PipelineError, PipelineError),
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
    connector = _connector(recorder)
    with pytest.raises(ConnectorError) as read:
        await connector.get_ticket("mock-tickets", "T-1")
    with pytest.raises(ConnectorError) as write:
        await connector.create_ticket("mock-tickets", DRAFT)
    assert (read.type, write.type) == (read_error, write_error)
    assert SECRET_TEXT not in f"{read.value} {write.value}"
    assert read.value.__cause__ is None
    assert write.value.__cause__ is None
    assert len(recorder.requests) == 2


async def test_non_json_response_is_a_pipeline_error() -> None:
    recorder = Recorder(lambda: httpx2.Response(200, text="<html>"))
    with pytest.raises(PipelineError):
        await _connector(recorder).get_ticket("mock-tickets", "T-1")


@pytest.mark.parametrize(
    ("error", "read_calls", "write_error"),
    [
        (httpx2.ConnectError("x"), 2, PipelineError),
        (httpx2.ConnectTimeout("x"), 2, PipelineError),
        (httpx2.ReadTimeout("x"), 1, WriteOutcomeUnknownError),
        (httpx2.RemoteProtocolError("x"), 1, WriteOutcomeUnknownError),
    ],
)
async def test_only_reads_are_retried_and_only_without_connection(
    error: Exception, read_calls: int, write_error: type[ConnectorError]
) -> None:
    reads = _fail(error)
    with pytest.raises(PipelineError) as read:
        await _connector(reads).get_ticket("mock-tickets", "T-1")
    assert read.type is PipelineError
    assert len(reads.requests) == read_calls

    writes = _fail(error)
    with pytest.raises(PipelineError) as write:
        await _connector(writes).create_ticket("mock-tickets", DRAFT)
    assert write.type is write_error
    assert len(writes.requests) == 1


async def test_each_write_leaves_one_log_line_without_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.connectors")
    await _connector(_respond(200, {"items": [TICKET]})).create_ticket("mock-tickets", DRAFT)
    with pytest.raises(WriteOutcomeUnknownError):
        await _connector(_respond(502, {})).comment_ticket("mock-tickets", "T\n2", SECRET_TEXT)
    await _connector(_respond(200, {"items": [TICKET]})).get_ticket("mock-tickets", "T-1")
    lines = [r.getMessage() for r in caplog.records if r.name == "app.connectors"]
    prefix = "connector write system=mock-tickets"
    assert lines == [
        f"{prefix} op=create external_id='T-1' outcome=ok",
        f"{prefix} op=comment external_id='T\\n2' outcome=WriteOutcomeUnknownError",
    ]
