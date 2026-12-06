"""Operating settings through Caddy (decisions 0034, 0046): only admins, effect without a restart,
and the guard of the tests against another ticket system."""

from typing import Any

import pytest

from tests.e2e.support import MOCK_TICKETS, TestUser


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


def test_the_tests_stop_when_another_ticket_system_is_set() -> None:
    admin = TestUser()
    admin.create_and_sign_in(role="admin")
    admin.post("/api/config/ticket_system", {"value": "jira", "expected": MOCK_TICKETS})
    try:
        with pytest.raises(RuntimeError, match="the API writes to jira"):
            TestUser().create_and_sign_in()
    finally:
        admin.post("/api/config/ticket_system/reset", {"expected": "jira"})
    assert admin.get("/api/ticket-options")["ticket_system"] == MOCK_TICKETS
