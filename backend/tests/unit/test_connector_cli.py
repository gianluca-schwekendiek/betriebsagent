"""Connector CLI: nothing is written without --confirm."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest

from app.connectors import cli
from app.connectors.n8n_client import N8nConnector
from app.core.settings import Settings

TICKET: dict[str, Any] = {
    "source_system": "mock-tickets",
    "external_id": "T-1",
    "synced_at": "2026-11-28T10:00:00Z",
    "subject": "Test",
    "description": "",
    "category": None,
    "urgency": "normal",
    "status": "open",
    "contact_id": None,
    "assignee": None,
    "comments": [],
}
CREATE = ["create-ticket", "--system", "mock-tickets", "--subject", "Test"]
COMMENT = ["comment-ticket", "--system", "mock-tickets", "T-1", "--text", "Hallo"]
UPDATE = ["update-ticket", "--system", "mock-tickets", "T-1", "--unassign"]


@pytest.fixture
def requests(monkeypatch: pytest.MonkeyPatch) -> list[httpx2.Request]:
    """Replace the connection to n8n and record every request."""
    recorded: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        recorded.append(request)
        if json.loads(request.content)["params"].get("id") == "T-404":
            return httpx2.Response(404, json={"error": "not_found"})
        return httpx2.Response(200, json={"items": [TICKET]})

    @asynccontextmanager
    async def fake_open(_settings: Settings) -> AsyncIterator[N8nConnector]:
        transport = httpx2.MockTransport(handler)
        async with httpx2.AsyncClient(transport=transport, base_url="http://n8n") as http:
            yield N8nConnector(http)

    monkeypatch.setattr(cli, "open_connector", fake_open)
    return recorded


@pytest.mark.parametrize(
    ("argv", "change"),
    [
        (
            CREATE,
            {
                "subject": "Test",
                "description": "",
                "category": "general",
                "urgency": "normal",
                "contact_id": None,
            },
        ),
        (COMMENT, {"text": "Hallo"}),
        (UPDATE, {"assignee": None}),
    ],
)
def test_without_confirm_only_the_plan_is_shown(
    requests: list[httpx2.Request],
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    change: dict[str, object],
) -> None:
    assert cli.main(argv) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)["change"] == change
    assert "nothing written" in output.err
    assert requests == []


@pytest.mark.parametrize("argv", [CREATE, COMMENT, UPDATE])
def test_confirm_writes_exactly_once(
    requests: list[httpx2.Request], capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    assert cli.main([*argv, "--confirm"]) == 0
    assert json.loads(capsys.readouterr().out)["external_id"] == "T-1"
    assert [request.url.path for request in requests] == ["/webhook/mock-tickets/write"]


def test_read_needs_no_confirm(
    requests: list[httpx2.Request], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["get-ticket", "--system", "mock-tickets", "T-1"]) == 0
    assert json.loads(capsys.readouterr().out)["external_id"] == "T-1"
    assert [request.url.path for request in requests] == ["/webhook/mock-tickets/read"]


def test_invalid_change_is_rejected(
    requests: list[httpx2.Request], capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["update-ticket", "--system", "mock-tickets", "T-1", "--confirm"]
    assert cli.main(argv) == 2
    assert "at least one field is required" in capsys.readouterr().err
    assert requests == []


def test_connector_error_sets_exit_code(
    requests: list[httpx2.Request], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["get-ticket", "--system", "mock-tickets", "T-404"]) == 1
    assert "NotFoundError" in capsys.readouterr().err
    assert len(requests) == 1
