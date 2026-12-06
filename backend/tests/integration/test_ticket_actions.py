"""Ticket actions from proposal to the single write, for the configured system only."""

import uuid
from typing import Any

import pytest

from app.approvals.interface import (
    ACTION_RULES,
    ASSIGN_TICKET,
    COMMENT_TICKET,
    SET_TICKET_STATUS,
    ApprovalInfo,
    ApprovalService,
    Decider,
    Decision,
    InvalidActionError,
    NewApproval,
)
from app.audit.interface import AuditService
from app.connectors.interface import TicketUpdate
from app.core.db import Database
from app.core.settings import Settings
from app.workflows.execution import ActionExecutor
from tests.integration.fakes import FakeWriter

pytestmark = pytest.mark.anyio

ACCOUNT = "5b10a2844c20165700ede21g"
JIRA = {"ticket_system": "jira", "ticket_assignees": f"Team Support={ACCOUNT}"}
DECIDER = Decider(user_id=uuid.uuid4(), roles=frozenset({"employee"}), areas=frozenset({"support"}))


def _service(database: Database, settings: Settings, **changes: Any) -> ApprovalService:
    return ApprovalService(database, settings.model_copy(update=changes))


async def _approved(
    database: Database, approvals: ApprovalService, action: str, args: dict[str, Any]
) -> ApprovalInfo:
    new = NewApproval(
        case_id=uuid.uuid4(),
        run_no=1,
        area="support",
        action=action,
        system=(await approvals.current_policy()).ticket_system,
        args=args,
        reason="unchecked model text",
        requested_by=uuid.uuid4(),
    )
    async with database.transaction() as session:
        approval_id = await approvals.create(session, new)
    info = await approvals.get(approval_id, DECIDER)
    return await approvals.decide(
        approval_id, DECIDER, Decision(kind="approve", fingerprint=info.fingerprint)
    )


async def _last_event(database: Database, info: ApprovalInfo) -> tuple[str, str | None]:
    events = await AuditService(database).list_events(info.case_id, ["support"])
    return events[-1].kind, events[-1].code


@pytest.mark.parametrize(
    ("action", "args", "change"),
    [
        (COMMENT_TICKET, {"ticket_id": "T-5001", "text": "Wir prüfen das."}, "Wir prüfen das."),
        (
            SET_TICKET_STATUS,
            {"ticket_id": "T-5001", "status": "closed"},
            TicketUpdate(status="closed"),
        ),
        (
            ASSIGN_TICKET,
            {"ticket_id": "T-5001", "assignee_name": "support-2", "assignee_id": "support-2"},
            TicketUpdate(assignee="support-2"),
        ),
    ],
)
async def test_each_action_sends_exactly_one_change(
    database: Database,
    migrated: Settings,
    action: str,
    args: dict[str, Any],
    change: str | TicketUpdate,
) -> None:
    approvals, writer = ApprovalService(database, migrated), FakeWriter()
    info = await _approved(database, approvals, action, args)
    executor = ActionExecutor(migrated, writer.open)
    for _ in range(2):
        assert await approvals.execute_once(info.id, executor.perform) == "executed"
    assert writer.changes == [("mock-tickets", "T-5001", change)]
    assert writer.writes == []
    assert await _last_event(database, info) == ("execution.executed", "ok")


async def test_jira_gets_the_account_id_of_the_approved_person(
    database: Database, migrated: Settings
) -> None:
    approvals, writer = _service(database, migrated, **JIRA), FakeWriter()
    args = {"ticket_id": "SCRUM-6", "assignee_name": "Team Support", "assignee_id": ACCOUNT}
    info = await _approved(database, approvals, ASSIGN_TICKET, args)
    assert info.system == "jira"
    executor = ActionExecutor(migrated, writer.open)
    assert await approvals.execute_once(info.id, executor.perform) == "executed"
    assert writer.changes == [("jira", "SCRUM-6", TicketUpdate(assignee=ACCOUNT))]


@pytest.mark.parametrize(
    "changes",
    [
        # The system was switched after the decision.
        {"ticket_system": "jira", "ticket_assignees": "support-2=support-2"},
        # The person behind the name changed.
        {"ticket_assignees": "support-2=someone-else"},
        # The person is no longer on the list.
        {"ticket_assignees": "support-1=support-1"},
    ],
    ids=str,
)
async def test_changed_configuration_blocks_approved_actions(
    database: Database, migrated: Settings, changes: dict[str, str]
) -> None:
    args = {"ticket_id": "T-5001", "assignee_name": "support-2", "assignee_id": "support-2"}
    info = await _approved(database, ApprovalService(database, migrated), ASSIGN_TICKET, args)
    writer = FakeWriter()
    after_restart = _service(database, migrated, **changes)
    executor = ActionExecutor(migrated, writer.open)
    assert await after_restart.execute_once(info.id, executor.perform) == "not_executed"
    assert writer.changes == []
    assert await _last_event(database, info) == ("execution.blocked", "invalid_action")


async def test_a_switch_also_refuses_new_approvals_for_the_old_system(
    database: Database, migrated: Settings
) -> None:
    args = {"ticket_id": "T-5001", "status": "closed"}
    approvals = ApprovalService(database, migrated)
    new = NewApproval(
        case_id=uuid.uuid4(),
        run_no=1,
        area="support",
        action=SET_TICKET_STATUS,
        system="mock-tickets",
        args=args,
        reason="x",
        requested_by=uuid.uuid4(),
    )
    async with database.transaction() as session:
        approval_id = await approvals.create(session, new)
    pending = await approvals.get(approval_id, DECIDER)
    jira = _service(database, migrated, **JIRA)
    with pytest.raises(InvalidActionError, match="system"):
        await jira.decide(
            approval_id, DECIDER, Decision(kind="approve", fingerprint=pending.fingerprint)
        )
    rejected = await jira.decide(
        approval_id, DECIDER, Decision(kind="reject", fingerprint=pending.fingerprint)
    )
    assert rejected.status == "rejected"


def test_every_ticket_action_has_a_rule() -> None:
    tickets = {name for name, rule in ACTION_RULES.items() if rule.follows_ticket_system}
    assert tickets == {"create_ticket", COMMENT_TICKET, SET_TICKET_STATUS, ASSIGN_TICKET}
    assert set(ACTION_RULES) == tickets | {"book_invoice", "draft_query"}
