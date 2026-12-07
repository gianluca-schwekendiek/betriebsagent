"""Ticket triage in the web chat: Caddy, API, DBOS, n8n and the mock ticket system.

The local stack uses the scripted model and TICKET_SYSTEM=mock-tickets, so no request leaves the
computer. Each test changes its own seed ticket; running the tests again gives the same result.
"""

import time
import uuid
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest

from app.core.settings import Settings
from tests.e2e.support import (
    TestUser,
    comment_authors,
    run_cli,
    tables_containing,
    ticket_numbers,
    ticket_row,
)

QUESTION = "Bis zu welchem Betrag darf der Support selbst etwas gutschreiben?"
# The knowledge sync starts with the API; give it time before a question counts as unanswered.
SYNC_SECONDS = 60


def _delete(user: TestUser) -> None:
    run_cli("app.privacy.cli", "delete-person", "--email", user.email, "--yes")


@pytest.fixture
def user() -> Iterator[TestUser]:
    user = TestUser()
    user.create_and_sign_in()
    yield user
    user.http.close()
    _delete(user)


def _approved_change(user: TestUser, message: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Send a change request, approve the proposal and return proposal and result."""
    started = user.start_chat(message)
    proposal = user.wait_for_reply(started["id"], len(started["messages"]))
    assert proposal["kind"] == "proposal", proposal["text"]
    assert proposal["approval_id"] is not None
    assert user.decide_approval(proposal["approval_id"])["status"] == "approved"
    result = user.wait_for_reply(started["id"], len(started["messages"]) + 1)
    return proposal, result


def test_the_chat_starts_with_the_ai_notice_and_answers_with_a_source(user: TestUser) -> None:
    deadline = time.monotonic() + SYNC_SECONDS
    while True:
        started = user.start_chat(QUESTION)
        assert started["messages"][0]["kind"] == "notice"
        assert "Hier antwortet eine KI" in started["messages"][0]["text"]
        reply = user.wait_for_reply(started["id"], len(started["messages"]))
        if reply["kind"] == "answer" or time.monotonic() > deadline:
            break
        time.sleep(2)
    assert reply["kind"] == "answer", reply["text"]
    assert reply["text"].startswith("Testmodell")
    # The reply names its model; the scripted model offers no choice (decision 0054).
    assert reply["model"] == "scripted"
    assert user.get("/api/models")["choices"] == []
    assert [source["label"] for source in reply["sources"]] == ["Q1"]
    # The source leads to its document on the knowledge page, readable for the person who asked.
    (source,) = reply["sources"]
    document = user.get(f"/api/knowledge/documents/{source['source']}/{source['external_id']}")
    assert document["document"]["external_id"] == source["external_id"]


def test_a_question_back_leads_to_a_status_change(user: TestUser) -> None:
    started = user.start_chat("Bitte setze mein Ticket auf erledigt.")
    question = user.wait_for_reply(started["id"], len(started["messages"]))
    assert question["kind"] == "answer"
    assert "Ticketnummer" in question["text"]

    asked = user.send(started["id"], "Es ist T-5009.")
    proposal = user.wait_for_reply(started["id"], len(asked["messages"]))
    assert proposal["kind"] == "proposal"
    assert "T-5009" in proposal["text"]
    user.decide_approval(proposal["approval_id"])
    result = user.wait_for_reply(started["id"], len(asked["messages"]) + 1)
    assert result["kind"] == "result"
    assert result["text"].startswith("Erledigt")
    assert ticket_row("T-5009")[0] == "closed"


def test_a_comment_is_written_once_after_the_approval(user: TestUser) -> None:
    marker = uuid.uuid4().hex
    proposal, result = _approved_change(user, f"Kommentiere T-5008: E2E {marker}")
    assert marker in proposal["text"]
    assert result["kind"] == "result"
    assert comment_authors("T-5008", marker) == ["betriebs-agent"]


def test_an_assignment_uses_the_configured_person(user: TestUser) -> None:
    proposal, result = _approved_change(user, "Weise T-5004 an support-2 zu.")
    approval = user.get(f"/api/approvals/{proposal['approval_id']}")
    assert approval["approved_args"] == {
        "ticket_id": "T-5004",
        "assignee_name": "support-2",
        "assignee_id": "support-2",
    }
    assert result["kind"] == "result"
    assert ticket_row("T-5004")[1] == "support-2"


def test_a_new_ticket_is_created_once(user: TestUser) -> None:
    marker = uuid.uuid4().hex
    _, result = _approved_change(user, f"Bitte lege ein Ticket an: E2E-Chat {marker}")
    (number,) = ticket_numbers(marker)
    assert f"(Ticket {number})" in result["text"]


def test_a_rejection_hands_over_and_writes_nothing(user: TestUser) -> None:
    marker = uuid.uuid4().hex
    started = user.start_chat(f"Kommentiere T-5008: abgelehnt {marker}")
    proposal = user.wait_for_reply(started["id"], len(started["messages"]))
    user.decide_approval(proposal["approval_id"], "reject")
    handover = user.wait_for_reply(started["id"], len(started["messages"]) + 1)
    assert handover["kind"] == "handover"
    assert "abgelehnt" in handover["text"]
    assert comment_authors("T-5008", marker) == []


def test_a_person_can_be_requested(user: TestUser) -> None:
    started = user.start_chat("Ich möchte bitte mit einem Menschen sprechen.")
    reply = user.wait_for_reply(started["id"], len(started["messages"]))
    assert reply["kind"] == "handover"


def test_others_see_neither_the_conversation_nor_the_content(user: TestUser) -> None:
    marker = uuid.uuid4().hex
    started = user.start_chat(f"Vertraulich {marker}?")
    user.wait_for_reply(started["id"], len(started["messages"]))
    case_id = started["messages"][-1]["case_id"]

    other = TestUser()
    other.create_and_sign_in()
    try:
        with pytest.raises(httpx2.HTTPStatusError, match="404"):
            other.get(f"/api/conversations/{started['id']}")
        assert other.get("/api/conversations") == []
        case = other.get(f"/api/cases/{case_id}")
        assert marker not in str(case)
        assert case["request_text"].startswith("Chat-Nachricht")
    finally:
        other.http.close()
        _delete(other)


def test_deleting_the_person_removes_the_conversations() -> None:
    user, marker, settings = TestUser(), uuid.uuid4().hex, Settings()
    user.create_and_sign_in()
    started = user.start_chat(f"Persönlich {marker}?")
    user.wait_for_reply(started["id"], len(started["messages"]))
    assert '"channels"."messages"' in tables_containing(settings.db_name, marker)
    _delete(user)
    assert tables_containing(settings.db_name, marker) == []
    user.http.close()
