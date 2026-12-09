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
# Jira has its own list of people (08.12.2026).
JIRA = {"ticket_system": "jira", "ticket_assignees_jira": f"Team Support={ACCOUNT}"}
DECIDER = Decider(user_id=uuid.uuid4(), roles=frozenset({"employee"}), areas=frozenset({"support"}))


def _service(database: Database, settings: Settings, **changes: Any) -> ApprovalService:
    return ApprovalService(database, settings.model_copy(update=changes))


def _usable(*systems: str) -> Any:
    """The systems that are set up, as the connections of the page Pipelines would say."""

    async def usable() -> frozenset[str]:
        return frozenset(systems)

    return usable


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


async def _pending(
    database: Database, approvals: ApprovalService, system: str, ticket: str
) -> ApprovalInfo:
    new = NewApproval(
        case_id=uuid.uuid4(),
        run_no=1,
        area="support",
        action=SET_TICKET_STATUS,
        system=system,
        args={"ticket_id": ticket, "status": "closed"},
        reason="x",
        requested_by=uuid.uuid4(),
    )
    async with database.transaction() as session:
        approval_id = await approvals.create(session, new)
    return await approvals.get(approval_id, DECIDER)


async def test_an_approval_keeps_its_system_while_that_one_is_set_up(
    database: Database, migrated: Settings
) -> None:
    """Switching systems freely (decisions 0030, 0053): after the switch to Zammad, an open
    approval for the mock is decided and written there, because the mock is still set up."""
    usable = _usable("mock-tickets", "zammad")
    before = ApprovalService(database, migrated, usable=usable)
    pending = await _pending(database, before, "mock-tickets", "T-5001")
    after = ApprovalService(
        database, migrated.model_copy(update={"ticket_system": "zammad"}), usable=usable
    )
    approved = await after.decide(
        pending.id, DECIDER, Decision(kind="approve", fingerprint=pending.fingerprint)
    )
    assert approved.status == "approved"
    writer = FakeWriter()
    assert await after.execute_once(pending.id, ActionExecutor(migrated, writer.open).perform) == (
        "executed"
    )
    assert writer.changes == [("mock-tickets", "T-5001", TicketUpdate(status="closed"))]
    # New proposals still go to the configured system only.
    with pytest.raises(InvalidActionError, match="system"):
        await _pending(database, after, "mock-tickets", "T-5002")


async def test_an_approval_of_a_system_that_is_not_set_up_is_refused_and_blocked(
    database: Database, migrated: Settings
) -> None:
    zammad = migrated.model_copy(update={"ticket_system": "zammad"})
    connected = ApprovalService(database, zammad, usable=_usable("mock-tickets", "zammad"))
    first = await _pending(database, connected, "zammad", "2")
    second = await _pending(database, connected, "zammad", "3")
    approved = await connected.decide(
        second.id, DECIDER, Decision(kind="approve", fingerprint=second.fingerprint)
    )
    disconnected = ApprovalService(database, zammad, usable=_usable("mock-tickets"))
    assert await disconnected.usable_ticket_systems() == {"mock-tickets"}
    with pytest.raises(InvalidActionError, match="system"):
        await disconnected.decide(
            first.id, DECIDER, Decision(kind="approve", fingerprint=first.fingerprint)
        )
    # Rejecting still works; an approved one is blocked instead of written.
    rejected = await disconnected.decide(
        first.id, DECIDER, Decision(kind="reject", fingerprint=first.fingerprint)
    )
    assert rejected.status == "rejected"
    writer = FakeWriter()
    executor = ActionExecutor(migrated, writer.open)
    assert await disconnected.execute_once(approved.id, executor.perform) == "not_executed"
    assert writer.changes == []
    assert await _last_event(database, approved) == ("execution.blocked", "invalid_action")


async def test_an_assignment_keeps_the_people_of_its_own_system(
    database: Database, migrated: Settings
) -> None:
    """08.12.2026: after a switch back to the mock, an assignment in Zammad is checked against
    the Zammad list and written with its Zammad ID."""
    lists = {"ticket_assignees_zammad": "Team Support=3", "ticket_assignees": "Team Support=t-1"}
    usable = _usable("mock-tickets", "zammad")
    zammad = ApprovalService(
        database,
        migrated.model_copy(update={"ticket_system": "zammad", **lists}),
        usable=usable,
    )
    new = NewApproval(
        case_id=uuid.uuid4(),
        run_no=1,
        area="support",
        action=ASSIGN_TICKET,
        system="zammad",
        args={"ticket_id": "2", "assignee_name": "Team Support", "assignee_id": "3"},
        reason="x",
        requested_by=uuid.uuid4(),
    )
    async with database.transaction() as session:
        approval_id = await zammad.create(session, new)
    pending = await zammad.get(approval_id, DECIDER)
    mock = ApprovalService(
        database,
        migrated.model_copy(update={"ticket_system": "mock-tickets", **lists}),
        usable=usable,
    )
    approved = await mock.decide(
        approval_id, DECIDER, Decision(kind="approve", fingerprint=pending.fingerprint)
    )
    writer = FakeWriter()
    assert await mock.execute_once(approved.id, ActionExecutor(migrated, writer.open).perform) == (
        "executed"
    )
    assert writer.changes == [("zammad", "2", TicketUpdate(assignee="3"))]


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
    assert set(ACTION_RULES) == tickets | {"book_invoice", "draft_query", "send_mail"}
