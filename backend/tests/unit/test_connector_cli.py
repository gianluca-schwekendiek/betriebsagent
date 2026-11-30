"""Connector CLI: it can read, but it has no way to write."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest

from app.connectors import cli
from app.connectors.n8n_client import N8nReader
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
    async def fake_open(_settings: Settings) -> AsyncIterator[N8nReader]:
        transport = httpx2.MockTransport(handler)
        async with httpx2.AsyncClient(transport=transport, base_url="http://n8n") as http:
            yield N8nReader(http)

    monkeypatch.setattr(cli, "open_reader", fake_open)
    return recorded


@pytest.mark.parametrize("confirm", [[], ["--confirm"]])
@pytest.mark.parametrize("argv", [CREATE, COMMENT, UPDATE])
def test_write_commands_do_not_exist(
    requests: list[httpx2.Request],
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    confirm: list[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main([*argv, *confirm])
    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
    assert requests == []


def test_cli_has_no_access_to_the_writer() -> None:
    assert not {"open_writer", "SystemWriter", "N8nWriter"} & set(vars(cli))
    assert not any(name.startswith(("create", "comment", "update")) for name in dir(N8nReader))


def test_read_uses_the_read_pipeline(
    requests: list[httpx2.Request], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["get-ticket", "--system", "mock-tickets", "T-1"]) == 0
    assert json.loads(capsys.readouterr().out)["external_id"] == "T-1"
    assert [request.url.path for request in requests] == ["/webhook/mock-tickets/read"]


def test_connector_error_sets_exit_code(
    requests: list[httpx2.Request], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["get-ticket", "--system", "mock-tickets", "T-404"]) == 1
    assert "NotFoundError" in capsys.readouterr().err
    assert len(requests) == 1
