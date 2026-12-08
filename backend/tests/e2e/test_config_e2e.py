"""Operating settings through Caddy (decisions 0034, 0046): only admins, effect without a restart,
and the guard of the tests against another ticket system."""

import os
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.support import MOCK_TICKETS, TestUser

SECRETS = Path(os.environ.get("APP_SECRETS_DIR", "/run/secrets"))
MOCK_SITE = "http://mocks:8100/zammad"
# Connecting imports, publishes, waits until n8n serves the pipeline and reads a test ticket.
CONNECT_TIMEOUT_SECONDS = 200


def _entry(page: dict[str, Any], key: str) -> dict[str, Any]:
    entry: dict[str, Any] = next(e for e in page["entries"] if e["key"] == key)
    return entry


def test_an_admin_changes_a_value_and_others_may_not() -> None:
    management = TestUser()
    management.create_and_sign_in(role="management")
    assert management.http.get("/api/config").status_code == 403

    admin = TestUser()
    admin.create_and_sign_in(role="admin")
    before = _entry(admin.get("/api/config"), "chat_history_messages")
    changed = str(int(before["value"]) + 1)
    page = admin.post(
        "/api/config/chat_history_messages", {"value": changed, "expected": before["value"]}
    )
    try:
        entry = _entry(page, "chat_history_messages")
        assert (entry["value"], entry["changed"], entry["changed_by_name"]) == (
            changed,
            True,
            "E2E-Testnutzer",
        )
        latest = admin.get("/api/config/history")[0]
        assert (latest["key"], latest["old_value"], latest["new_value"]) == (
            "chat_history_messages",
            before["value"],
            changed,
        )
    finally:
        admin.post("/api/config/chat_history_messages/reset", {"expected": changed})
    assert not _entry(admin.get("/api/config"), "chat_history_messages")["changed"]


def _send(admin: TestUser, method: str, path: str, body: object | None = None) -> Any:
    csrf = admin.get("/api/auth/session")["csrf_token"]
    response = admin.http.request(
        method, path, json=body, headers={"X-CSRF-Token": csrf}, timeout=CONNECT_TIMEOUT_SECONDS
    )
    response.raise_for_status()
    return response.json()


def test_the_tests_stop_when_another_ticket_system_is_set() -> None:
    """Only a system that is set up can be chosen (decisions 0030, 0053): the test connects the
    Zammad mock, chooses it and checks the guard of the tests."""
    admin = TestUser()
    admin.create_and_sign_in(role="admin")
    if "jira" not in admin.get("/api/config")["usable_ticket_systems"]:
        csrf = admin.get("/api/auth/session")["csrf_token"]
        refused = admin.http.post(
            "/api/config/ticket_system",
            json={"value": "jira", "expected": MOCK_TICKETS},
            headers={"X-CSRF-Token": csrf},
        )
        assert refused.status_code == 422
    token = (SECRETS / "mocks_api_token").read_text(encoding="utf-8").strip()
    connection = {"system": "zammad", "site": MOCK_SITE, "values": {"api_token": token}}
    assert _send(admin, "POST", "/api/pipelines/connections", connection)["status"] == "connected"
    try:
        admin.post("/api/config/ticket_system", {"value": "zammad", "expected": MOCK_TICKETS})
        try:
            with pytest.raises(RuntimeError, match="the API writes to zammad"):
                TestUser().create_and_sign_in()
        finally:
            admin.post("/api/config/ticket_system/reset", {"expected": "zammad"})
    finally:
        _send(admin, "DELETE", "/api/pipelines/connections/zammad")
    assert admin.get("/api/ticket-options")["ticket_system"] == MOCK_TICKETS
