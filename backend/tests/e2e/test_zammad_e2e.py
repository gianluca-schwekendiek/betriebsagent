"""Zammad connected on the page Pipelines (decision 0053): an admin connects the mock through the
API, the pipelines read and write it, and disconnecting takes them offline again."""

import json
import os
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest

from tests.e2e.support import TestUser

N8N_INTERNAL_URL = os.environ.get("E2E_N8N_INTERNAL_URL", "http://n8n:5678")
SECRETS = Path(os.environ.get("APP_SECRETS_DIR", "/run/secrets"))
TESTDATA = Path(__file__).resolve().parents[3] / "pipelines" / "zammad" / "testdata"
MOCK_SITE = "http://mocks:8100/zammad"
WAIT_SECONDS = 60
# Connecting imports, publishes, waits until n8n serves the pipeline and reads a test ticket.
CONNECT_TIMEOUT_SECONDS = 200


@pytest.fixture(scope="module")
def webhooks() -> Iterator[httpx2.Client]:
    token = (SECRETS / "n8n_webhook_token").read_text(encoding="utf-8").strip()
    with httpx2.Client(
        base_url=f"{N8N_INTERNAL_URL}/webhook/", headers={"X-Pipeline-Token": token}, timeout=30
    ) as client:
        yield client


def _send(admin: TestUser, method: str, path: str, body: object | None = None) -> Any:
    csrf = admin.get("/api/auth/session")["csrf_token"]
    response = admin.http.request(
        method,
        path,
        json=body,
        headers={"X-CSRF-Token": csrf},
        timeout=CONNECT_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


def _ticket(webhooks: httpx2.Client, pipeline: str, op: str, params: object) -> dict[str, Any]:
    body = {"object": "ticket", "op": op, "params": params}
    response = webhooks.post(f"zammad/{pipeline}", json=body)
    assert response.status_code == 200, response.text
    (ticket,) = response.json()["items"]
    assert datetime.fromisoformat(ticket.pop("synced_at")).utcoffset() == timedelta(0)
    assert isinstance(ticket, dict)
    return ticket


def _wait_for(webhooks: httpx2.Client, path: str, status: int) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while (response := webhooks.post(path, json={})).status_code != status:
        assert time.monotonic() < deadline, f"{path}: {response.status_code}, expected {status}"
        time.sleep(1)


def test_an_admin_connects_zammad_the_pipelines_work_and_disconnecting_ends_them(
    webhooks: httpx2.Client,
) -> None:
    admin = TestUser()
    admin.create_and_sign_in(role="admin")
    token = (SECRETS / "mocks_api_token").read_text(encoding="utf-8").strip()
    wrong = {"system": "zammad", "site": MOCK_SITE, "values": {"api_token": "falsch"}}
    try:
        # A wrong token: the pipelines run, but the test read fails.
        failed = _send(admin, "POST", "/api/pipelines/connections", wrong)
        assert (failed["status"], failed["code"]) == ("failed", "test_failed")
        body = wrong | {"values": {"api_token": token}}
        connected = _send(admin, "POST", "/api/pipelines/connections", body)
        assert (connected["status"], connected["code"], connected["site"]) == (
            "connected",
            None,
            MOCK_SITE,
        )
        # Connecting waits for the read pipeline only. n8n may start the write pipeline a moment
        # later; the connector waits for it before every write as well (decision 0021).
        _wait_for(webhooks, "zammad/write", 400)
        for case in sorted(TESTDATA.glob("*.json")):
            data = json.loads(case.read_text(encoding="utf-8"))
            response = webhooks.post(f"zammad/{data['pipeline']}", json=data["request"])
            assert response.status_code == data["status"], case.name
            answer = response.json()
            for item in answer.get("items", []):
                item.pop("synced_at")
            assert answer == data["response"], case.name

        # Quotes, braces and expression syntax arrive unchanged (data, never code).
        text = 'Zeile 1\n"Zitat" {{ 1 + 1 }} ={{ $json }} ä'
        created = _ticket(
            webhooks,
            "write",
            "create",
            {"subject": "E2E Zammad", "description": text, "urgency": "high"},
        )
        ticket_id = created["external_id"]
        assert ticket_id.isdigit()
        assert (created["description"], created["urgency"], created["status"]) == (
            text,
            "high",
            "open",
        )
        assert (created["assignee"], created["comments"]) == (None, [])
        noted = _ticket(webhooks, "write", "comment", {"id": ticket_id, "text": text})
        assert [c["text"] for c in noted["comments"]] == [text]
        assert (
            _ticket(webhooks, "write", "update", {"id": ticket_id, "assignee": "4"})["assignee"]
            == "4"
        )
        moved = _ticket(webhooks, "write", "update", {"id": ticket_id, "status": "in_progress"})
        assert (moved["status"], moved["assignee"]) == ("in_progress", "4")
        assert (
            _ticket(webhooks, "write", "update", {"id": ticket_id, "assignee": None})["assignee"]
            is None
        )
        closed = _ticket(webhooks, "write", "update", {"id": ticket_id, "status": "closed"})
        assert closed["status"] == "closed"
        assert _ticket(webhooks, "read", "get", {"id": ticket_id}) == closed
        missing = webhooks.post(
            "zammad/write",
            json={"object": "ticket", "op": "comment", "params": {"id": "999999", "text": "x"}},
        )
        assert (missing.status_code, missing.json()) == (404, {"error": "not_found"})
        listed = admin.get("/api/pipelines/connections")
        assert [(c["system"], c["status"]) for c in listed if c["system"] == "zammad"] == [
            ("zammad", "connected")
        ]
    finally:
        gone = _send(admin, "DELETE", "/api/pipelines/connections/zammad")
        assert gone["status"] == "disconnected"
    for direction in ("read", "write"):
        _wait_for(webhooks, f"zammad/{direction}", 404)
