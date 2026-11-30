"""Request, proposal, approval and ticket: Caddy, API, DBOS, n8n and the mock ticket system.

The local stack uses the scripted model, so no request leaves the computer.
"""

import uuid
from collections.abc import Iterator

import pytest

from tests.e2e.support import TestUser, run_cli, ticket_numbers


@pytest.fixture
def user() -> Iterator[TestUser]:
    user = TestUser()
    user.create_and_sign_in()
    yield user
    user.http.close()
    run_cli("app.auth.cli", "delete-person", "--email", user.email, "--yes")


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
