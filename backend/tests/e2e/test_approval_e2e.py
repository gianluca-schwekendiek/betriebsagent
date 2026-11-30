"""Request, proposal, approval and ticket: Caddy, API, DBOS, n8n and the mock ticket system.

The local stack uses the scripted model, so no request leaves the computer.
"""

import uuid
from collections.abc import Iterator

import httpx2
import pytest

from app.core.settings import Settings
from tests.e2e.support import TestUser, run_cli, tables_containing, ticket_numbers


def _delete(user: TestUser) -> None:
    """The running API deletes the data; the command fails unless everything is deleted."""
    run_cli("app.privacy.cli", "delete-person", "--email", user.email, "--yes")


@pytest.fixture
def user() -> Iterator[TestUser]:
    user = TestUser()
    user.create_and_sign_in()
    yield user
    user.http.close()
    _delete(user)


def test_ticket_is_created_once_and_only_after_the_approval(user: TestUser) -> None:
    marker = uuid.uuid4().hex
    case_id = user.request_ticket(marker)
    case = user.wait_for(case_id, "waiting")
    assert case["model"] == "scripted"
    assert ticket_numbers(marker) == []

    for _ in range(2):
        assert user.approve(case)["status"] == "approved"
    done = user.wait_for(case_id, "completed")
    execution = done["approvals"][0]["execution"]
    assert execution["outcome"] == "executed"
    assert ticket_numbers(marker) == [execution["external_id"]]
    assert [event["kind"] for event in done["events"]] == [
        "case.created",
        "model.called",
        "approval.requested",
        "case.waiting",
        "approval.decided",
        "execution.started",
        "execution.executed",
        "case.completed",
    ]


def test_rejected_ticket_is_never_created(user: TestUser) -> None:
    marker = uuid.uuid4().hex
    case_id = user.request_ticket(marker)
    (approval,) = user.wait_for(case_id, "waiting")["approvals"]
    decision = {"kind": "reject", "fingerprint": approval["fingerprint"]}
    user.post(f"/api/approvals/{approval['id']}/decision", decision)
    assert user.wait_for(case_id, "needs_human")["code"] == "rejected"
    assert ticket_numbers(marker) == []


def test_question_is_answered_without_an_approval(user: TestUser) -> None:
    body = {"request_id": str(uuid.uuid4()), "text": "Wie geht es dem Drucker?"}
    case = user.wait_for(user.post("/api/cases", body)["id"], "completed")
    assert case["answer_text"].startswith("Testmodell")
    assert case["approvals"] == []


def test_deleted_person_leaves_no_content_in_the_application_databases() -> None:
    user, marker, settings = TestUser(), uuid.uuid4().hex, Settings()
    user.create_and_sign_in()
    case_id = user.request_ticket(marker)
    case = user.wait_for(case_id, "waiting")
    approval_id = user.approve(case)["id"]
    user.wait_for(case_id, "completed")
    assert '"workflows"."cases"' in tables_containing(settings.db_name, marker)
    for workflow_key in (case_id, approval_id):
        assert tables_containing(settings.workflow_db_name, workflow_key)

    _delete(user)
    assert tables_containing(settings.db_name, marker) == []
    assert tables_containing(settings.db_name, user.email) == []
    # Only the history remains, without content.
    assert tables_containing(settings.db_name, case_id) == ['"audit"."case_events"']
    for value in (marker, case_id, approval_id):
        assert tables_containing(settings.workflow_db_name, value) == []
    with pytest.raises(httpx2.HTTPStatusError, match="401"):
        user.get("/api/cases")
    user.http.close()
