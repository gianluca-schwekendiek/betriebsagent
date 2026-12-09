"""Approvals: decisions, rights, deadlines, single execution and resolution of unknown outcomes."""

import asyncio
import logging
import os
import sys
import uuid
from asyncio.subprocess import PIPE
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals import service as service_module
from app.approvals.interface import (
    ACTION_RULES,
    CREATE_TICKET,
    ApprovalConflictError,
    ApprovalInfo,
    ApprovalNotFoundError,
    ApprovalService,
    ApprovedAction,
    Decider,
    Decision,
    ExecutionNotAllowedError,
    InvalidActionError,
    NewApproval,
    NotAllowedError,
    PerformResult,
    ResolutionRequest,
)
from app.audit.interface import AuditService, NewEvent
from app.auth.interface import (
    AREA_FINANCE,
    AREA_SUPPORT,
    ROLE_ACCOUNTING,
    ROLE_EMPLOYEE,
    ROLE_MANAGEMENT,
)
from app.core.db import Database, database_url
from app.core.settings import Settings

pytestmark = pytest.mark.anyio

SECRET_TEXT = "content-that-must-not-leak"
ARGS: dict[str, Any] = {
    "subject": SECRET_TEXT,
    "description": "Zeile 1\nZeile 2",
    "category": "general",
    "urgency": "normal",
    "contact_id": None,
}
EXECUTED = PerformResult(outcome="executed", code="ok", external_id="T-1")


def _decider(role: str = "employee", area: str = "support") -> Decider:
    return Decider(user_id=uuid.uuid4(), roles=frozenset({role}), areas=frozenset({area}))


class Performer:
    """Counts the calls; `before` runs inside the call."""

    def __init__(
        self,
        result: PerformResult = EXECUTED,
        before: Callable[[ApprovedAction], Awaitable[None]] | None = None,
    ) -> None:
        self.result = result
        self.before = before
        self.calls: list[ApprovedAction] = []

    async def __call__(self, action: ApprovedAction) -> PerformResult:
        self.calls.append(action)
        if self.before is not None:
            await self.before(action)
        return self.result


@pytest.fixture
def approvals(database: Database, migrated: Settings) -> ApprovalService:
    return ApprovalService(database, migrated)


@pytest.fixture
def fast(database: Database, migrated: Settings) -> ApprovalService:
    """Short limits: the call times out after 0.3 s, the claim ends after 1 s."""
    limits = {"execution_timeout_seconds": 0.3, "execution_claim_seconds": 1.0}
    return ApprovalService(database, migrated.model_copy(update=limits))


def _new(**changes: Any) -> NewApproval:
    new = NewApproval(
        case_id=uuid.uuid4(),
        run_no=1,
        area="support",
        action=CREATE_TICKET,
        system="mock-tickets",
        args=ARGS,
        reason="unchecked model text",
        requested_by=uuid.uuid4(),
    )
    return replace(new, **changes)


async def _create(database: Database, approvals: ApprovalService, **changes: Any) -> ApprovalInfo:
    async with database.transaction() as session:
        approval_id = await approvals.create(session, _new(**changes))
    return await approvals.get(approval_id, _decider())


async def _approved(database: Database, approvals: ApprovalService) -> ApprovalInfo:
    info = await _create(database, approvals)
    decision = Decision(kind="approve", fingerprint=info.fingerprint)
    return await approvals.decide(info.id, _decider(), decision)


async def _sql(database: Database, statement: str, approval_id: uuid.UUID) -> None:
    async with database.transaction() as session:
        await session.execute(text(statement), {"id": approval_id})


async def _events(database: Database, info: ApprovalInfo) -> list[tuple[str, str | None]]:
    events = await AuditService(database).list_events(info.case_id, ["support"])
    return [(event.kind, event.code) for event in events]


async def _unknown(database: Database, approvals: ApprovalService) -> ApprovalInfo:
    """An approval with an unknown outcome whose waiting period has passed."""
    info = await _approved(database, approvals)
    performer = Performer(PerformResult(outcome="unknown", code="upstream_error"))
    assert await approvals.execute_once(info.id, performer) == "unknown"
    await _sql(
        database,
        "UPDATE approvals.executions SET deadline_at = clock_timestamp() WHERE approval_id = :id",
        info.id,
    )
    return info


# ----- proposals ----------------------------------------------------------------------


def test_rules_use_the_codes_of_the_auth_module() -> None:
    for name, rule in ACTION_RULES.items():
        if rule.follows_ticket_system:
            assert rule.area == AREA_SUPPORT
            assert rule.roles == {ROLE_EMPLOYEE, ROLE_MANAGEMENT}
            # Only one of them at a time: the one in TICKET_SYSTEM (test_ticket_actions.py).
            assert rule.systems == {"mock-tickets", "jira", "zammad"}
        elif name == "send_mail":
            # Mails of the agent (decision 0060): only management decides, to the mailbox.
            assert rule.area == AREA_SUPPORT
            assert rule.roles == {ROLE_MANAGEMENT}
            assert rule.kind == "mail"
            assert rule.systems == {"mock-mail", "gmail", "imap"}
            assert rule.changeable == frozenset({"recipients", "cc", "subject", "text"})
        else:
            # Incoming invoices (milestone 6), decided by accounting. Since decision 0055 to the
            # configured accounting system or mailbox, one at a time (test_invoices.py).
            assert rule.area == AREA_FINANCE
            assert rule.roles == {ROLE_ACCOUNTING, ROLE_MANAGEMENT}
            kind, systems = {
                "book_invoice": ("accounting", {"mock-accounting", "lexware"}),
                "draft_query": ("mail", {"mock-mail", "gmail", "imap"}),
            }[name]
            assert rule.kind == kind
            assert rule.systems == systems


async def test_proposal_is_stored_with_an_event(
    database: Database, approvals: ApprovalService
) -> None:
    info = await _create(database, approvals)
    assert (info.status, info.proposed_args, info.approved_args) == ("pending", ARGS, None)
    assert info.expires_at - info.created_at == timedelta(days=7)
    assert await _events(database, info) == [("approval.requested", "create_ticket")]


@pytest.mark.parametrize(
    "changes",
    [
        {"system": "jira"},
        {"system": "mock-crm"},
        {"area": "finance"},
        {"action": "delete_ticket"},
        {"args": {key: value for key, value in ARGS.items() if key != "contact_id"}},
        {"args": ARGS | {"assignee": None}},
        {"args": ARGS | {"subject": ""}},
        {"args": ARGS | {"subject": "two\nlines"}},
        {"args": ARGS | {"description": "null \x00 byte"}},
        {"args": ARGS | {"urgency": "urgent"}},
        {"args": ARGS | {"contact_id": "../K-1"}},
        {"args": ARGS | {"category": 5}},
    ],
    ids=str,
)
async def test_invalid_proposals_are_rejected_without_naming_values(
    database: Database, approvals: ApprovalService, changes: dict[str, Any]
) -> None:
    new = _new(**changes)

    async def create() -> None:
        async with database.transaction() as session:
            await approvals.create(session, new)

    with pytest.raises(InvalidActionError) as error:
        await create()
    assert error.value.__cause__ is None
    assert SECRET_TEXT not in str(error.value)
    assert await AuditService(database).list_events(new.case_id, ["support", "finance"]) == []


async def test_one_proposal_per_run(database: Database, approvals: ApprovalService) -> None:
    info = await _create(database, approvals)
    with pytest.raises(IntegrityError):
        await _create(database, approvals, case_id=info.case_id)


# ----- decisions ----------------------------------------------------------------------


async def test_approve(database: Database, approvals: ApprovalService) -> None:
    info, decider = await _create(database, approvals), _decider("management")
    decision = Decision(kind="approve", fingerprint=info.fingerprint)
    decided = await approvals.decide(info.id, decider, decision)
    assert (decided.status, decided.approved_args) == ("approved", ARGS)
    assert decided.decided_by == decider.user_id
    assert decided.execute_until is not None
    assert decided.decided_at is not None
    assert decided.execute_until - decided.decided_at == timedelta(minutes=60)
    assert (await _events(database, info))[1:] == [("approval.decided", "approved")]


async def test_the_requester_may_decide(database: Database, approvals: ApprovalService) -> None:
    decider = _decider()
    info = await _create(database, approvals, requested_by=decider.user_id)
    decision = Decision(kind="approve", fingerprint=info.fingerprint)
    assert (await approvals.decide(info.id, decider, decision)).status == "approved"


async def test_change_keeps_the_proposal(database: Database, approvals: ApprovalService) -> None:
    info = await _create(database, approvals)
    changed = ARGS | {"subject": "Neuer Betreff"}
    decision = Decision(kind="change", fingerprint=info.fingerprint, args=changed)
    decided = await approvals.decide(info.id, _decider(), decision)
    assert (decided.proposed_args, decided.approved_args) == (ARGS, changed)
    assert (await _events(database, info))[-1] == ("approval.decided", "approved_with_changes")


@pytest.mark.parametrize(
    "decision",
    [
        Decision(kind="change", fingerprint="", args=None),
        Decision(kind="change", fingerprint="", args={"subject": "only one field"}),
        Decision(kind="change", fingerprint="", args=ARGS | {"system": "jira"}),
        Decision(kind="approve", fingerprint="", args=ARGS),
    ],
    ids=str,
)
async def test_invalid_changes_leave_the_approval_pending(
    database: Database, approvals: ApprovalService, decision: Decision
) -> None:
    info = await _create(database, approvals)
    with pytest.raises(InvalidActionError):
        await approvals.decide(info.id, _decider(), replace(decision, fingerprint=info.fingerprint))
    assert (await approvals.get(info.id, _decider())).status == "pending"
    assert len(await _events(database, info)) == 1


async def test_outdated_page_is_rejected(database: Database, approvals: ApprovalService) -> None:
    info = await _create(database, approvals)
    with pytest.raises(ApprovalConflictError, match="outdated"):
        await approvals.decide(info.id, _decider(), Decision(kind="approve", fingerprint="0" * 64))
    assert (await approvals.get(info.id, _decider())).status == "pending"


async def test_same_decision_is_repeatable_but_not_another_one(
    database: Database, approvals: ApprovalService
) -> None:
    info, decider = await _create(database, approvals), _decider()
    approve = Decision(kind="approve", fingerprint=info.fingerprint)
    first = await approvals.decide(info.id, decider, approve)
    assert await approvals.decide(info.id, decider, approve) == first
    changed = replace(approve, kind="change", args=ARGS | {"subject": "Anders"})
    for other in (replace(approve, kind="reject"), changed):
        with pytest.raises(ApprovalConflictError, match="approved"):
            await approvals.decide(info.id, decider, other)
    with pytest.raises(ApprovalConflictError, match="approved"):
        await approvals.decide(info.id, _decider(), approve)
    assert len(await _events(database, info)) == 2


async def test_only_one_of_two_simultaneous_decisions_counts(
    database: Database, approvals: ApprovalService
) -> None:
    info = await _create(database, approvals)
    decisions = [
        approvals.decide(info.id, _decider(), Decision(kind=kind, fingerprint=info.fingerprint))
        for kind in ("approve", "reject", "approve", "reject")
    ]
    results = await asyncio.gather(*decisions, return_exceptions=True)
    assert sum(isinstance(result, ApprovalInfo) for result in results) == 1
    assert sum(isinstance(result, ApprovalConflictError) for result in results) == 3
    assert len(await _events(database, info)) == 2


async def test_expired_approval_cannot_be_decided(
    database: Database, approvals: ApprovalService
) -> None:
    info = await _create(database, approvals)
    assert await approvals.expire_due() == 0
    await _sql(
        database,
        "UPDATE approvals.approvals SET expires_at = clock_timestamp() WHERE id = :id",
        info.id,
    )
    decision = Decision(kind="approve", fingerprint=info.fingerprint)
    with pytest.raises(ApprovalConflictError, match="expired"):
        await approvals.decide(info.id, _decider(), decision)
    assert await approvals.expire_due() == 1
    assert await approvals.expire_due() == 0
    with pytest.raises(ApprovalConflictError, match="expired"):
        await approvals.decide(info.id, _decider(), decision)
    assert (await _events(database, info))[-1] == ("approval.expired", "expired")


async def test_unknown_action_version_cannot_be_approved(
    database: Database, approvals: ApprovalService
) -> None:
    info = await _create(database, approvals)
    await _sql(
        database, "UPDATE approvals.approvals SET action_version = 99 WHERE id = :id", info.id
    )
    decision = Decision(kind="approve", fingerprint=info.fingerprint)
    with pytest.raises(ApprovalConflictError, match="unknown_action_version"):
        await approvals.decide(info.id, _decider(), decision)
    assert (await approvals.get(info.id, _decider())).status == "pending"


async def test_decision_and_event_are_stored_together(
    database: Database, approvals: ApprovalService, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = await _create(database, approvals)
    monkeypatch.setattr(service_module, "append_event", _failing_append)
    with pytest.raises(RuntimeError, match="no event"):
        await approvals.decide(
            info.id, _decider(), Decision(kind="approve", fingerprint=info.fingerprint)
        )
    assert (await approvals.get(info.id, _decider())).status == "pending"


async def _failing_append(_session: AsyncSession, _event: NewEvent) -> None:
    msg = "no event"
    raise RuntimeError(msg)


# ----- rights -------------------------------------------------------------------------


async def test_other_areas_do_not_see_the_approval(
    database: Database, approvals: ApprovalService
) -> None:
    info, outsider = await _unknown(database, approvals), _decider("management", "finance")
    decision = Decision(kind="approve", fingerprint=info.fingerprint)
    resolution = ResolutionRequest(resolution="not_executed", reason="checked")
    assert await approvals.list_approvals(outsider, "all") == []
    assert await approvals.list_for_case(info.case_id, outsider) == []
    with pytest.raises(ApprovalNotFoundError):
        await approvals.get(info.id, outsider)
    with pytest.raises(ApprovalNotFoundError):
        await approvals.decide(info.id, outsider, decision)
    with pytest.raises(ApprovalNotFoundError):
        await approvals.resolve(info.id, outsider, resolution)


async def test_wrong_role_may_see_but_not_decide_or_resolve(
    database: Database, approvals: ApprovalService
) -> None:
    pending, unknown = await _create(database, approvals), await _unknown(database, approvals)
    accountant = _decider("accounting")
    assert (await approvals.get(pending.id, accountant)).id == pending.id
    with pytest.raises(NotAllowedError):
        await approvals.decide(
            pending.id, accountant, Decision(kind="reject", fingerprint=pending.fingerprint)
        )
    with pytest.raises(NotAllowedError):
        await approvals.resolve(
            unknown.id, accountant, ResolutionRequest(resolution="not_executed", reason="checked")
        )


# ----- single execution ---------------------------------------------------------------


async def test_action_is_performed_exactly_once(
    database: Database, approvals: ApprovalService
) -> None:
    info, performer = await _approved(database, approvals), Performer()
    assert await approvals.execute_once(info.id, performer) == "executed"
    assert await approvals.execute_once(info.id, performer) == "executed"
    (action,) = performer.calls
    assert action.args.model_dump(mode="json") == info.approved_args
    assert (action.system, action.action) == ("mock-tickets", "create_ticket")
    stored = await approvals.get(info.id, _decider())
    assert stored.execution is not None
    assert stored.execution.external_id == "T-1"
    assert (await _events(database, info))[2:] == [
        ("execution.started", "create_ticket"),
        ("execution.executed", "ok"),
    ]


def _read(file: Path) -> str:
    return file.read_text(encoding="utf-8")


async def test_several_processes_perform_only_once(
    database: Database, approvals: ApprovalService, migrated: Settings, tmp_path: Path
) -> None:
    info, calls = await _approved(database, approvals), tmp_path / "calls"
    command = ["-m", "tests.integration.execute_probe", str(info.id), str(calls)]
    environment = {**os.environ, "APP_ENV": "test", "DB_NAME": migrated.db_name}
    processes = [
        await asyncio.create_subprocess_exec(
            sys.executable, *command, env=environment, stdin=PIPE, stdout=PIPE
        )
        for _ in range(4)
    ]
    try:
        async with asyncio.timeout(60):
            for process in processes:
                assert process.stdout is not None
                assert await process.stdout.readline() == b"ready\n"
            # All of them are connected and start at the same time.
            for process in processes:
                assert process.stdin is not None
                process.stdin.write(b"start\n")
            outcomes = [(await process.communicate())[0] for process in processes]
    finally:
        for process in processes:
            if process.returncode is None:
                process.kill()
                await process.wait()
    assert outcomes == [b"executed\n"] * 4
    assert _read(calls) == "call\n"


async def test_parallel_connections_perform_only_once(
    database: Database, approvals: ApprovalService, migrated: Settings
) -> None:
    info = await _approved(database, approvals)

    async def slow(_action: ApprovedAction) -> None:
        await asyncio.sleep(0.5)

    performer = Performer(before=slow)
    databases = [Database(database_url(migrated)) for _ in range(5)]
    try:
        outcomes = await asyncio.gather(
            *(ApprovalService(db, migrated).execute_once(info.id, performer) for db in databases)
        )
    finally:
        for db in databases:
            await db.dispose()
    assert outcomes == ["executed"] * 5
    assert len(performer.calls) == 1


async def test_claim_and_event_are_committed_before_the_call(
    database: Database, approvals: ApprovalService
) -> None:
    info = await _approved(database, approvals)

    async def check(_action: ApprovedAction) -> None:
        stored = await approvals.get(info.id, _decider())
        assert stored.execution is not None
        assert stored.execution.outcome is None
        assert (await _events(database, info))[-1] == ("execution.started", "create_ticket")

    assert await approvals.execute_once(info.id, Performer(before=check)) == "executed"


async def test_nothing_is_performed_without_an_event(
    database: Database, approvals: ApprovalService, monkeypatch: pytest.MonkeyPatch
) -> None:
    info, performer = await _approved(database, approvals), Performer()
    with monkeypatch.context() as patch:
        patch.setattr(service_module, "append_event", _failing_append)
        with pytest.raises(RuntimeError, match="no event"):
            await approvals.execute_once(info.id, performer)
    assert performer.calls == []
    assert (await approvals.get(info.id, _decider())).execution is None


async def test_only_approved_actions_are_performed(
    database: Database, approvals: ApprovalService
) -> None:
    performer = Performer()
    pending, rejected = await _create(database, approvals), await _create(database, approvals)
    await approvals.decide(
        rejected.id, _decider(), Decision(kind="reject", fingerprint=rejected.fingerprint)
    )
    for info in (pending, rejected):
        with pytest.raises(ExecutionNotAllowedError):
            await approvals.execute_once(info.id, performer)
    with pytest.raises(ApprovalNotFoundError):
        await approvals.execute_once(uuid.uuid4(), performer)
    assert performer.calls == []


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("execute_until = clock_timestamp()", "execution_expired"),
        ("action_version = 99", "unknown_action_version"),
        ("system = 'jira'", "invalid_action"),
        ('approved_args = approved_args || \'{"subject": "x"}\'', "fingerprint_mismatch"),
        ("approved_args = approved_args - 'urgency'", "invalid_action"),
    ],
)
async def test_changed_or_expired_actions_are_blocked_for_good(
    database: Database, approvals: ApprovalService, change: str, code: str
) -> None:
    info, performer = await _approved(database, approvals), Performer()
    statement = f"UPDATE approvals.approvals SET {change} WHERE id = :id"  # noqa: S608
    await _sql(database, statement, info.id)
    for _ in range(2):
        assert await approvals.execute_once(info.id, performer) == "not_executed"
    assert performer.calls == []
    assert (await _events(database, info))[-1] == ("execution.blocked", code)


async def test_errors_and_timeouts_are_unknown_and_never_repeated(
    database: Database, fast: ApprovalService, caplog: pytest.LogCaptureFixture
) -> None:
    async def fail(_action: ApprovedAction) -> None:
        raise ValueError(SECRET_TEXT)

    async def hang(_action: ApprovedAction) -> None:
        await asyncio.sleep(10)

    caplog.set_level(logging.DEBUG, logger="app")
    for before, code in ((fail, "unexpected_error"), (hang, "timeout")):
        info, performer = await _approved(database, fast), Performer(before=before)
        for _ in range(2):
            assert await fast.execute_once(info.id, performer) == "unknown"
        assert len(performer.calls) == 1
        assert (await _events(database, info))[-1] == ("execution.unknown", code)
    assert SECRET_TEXT not in caplog.text


async def test_cancelled_execution_becomes_unknown_after_its_deadline(
    database: Database, fast: ApprovalService
) -> None:
    info, started = await _approved(database, fast), asyncio.Event()

    async def wait(_action: ApprovedAction) -> None:
        started.set()
        await asyncio.sleep(10)

    performer = Performer(before=wait)
    task = asyncio.create_task(fast.execute_once(info.id, performer))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    stored = await fast.get(info.id, _decider())
    assert stored.execution is not None
    assert stored.execution.outcome is None

    assert await fast.execute_once(info.id, performer) == "unknown"
    assert len(performer.calls) == 1
    assert (await _events(database, info))[-1] == ("execution.unknown", "no_result")


async def test_only_saving_is_repeated_after_a_database_error(
    database: Database, approvals: ApprovalService, monkeypatch: pytest.MonkeyPatch
) -> None:
    info, performer = await _approved(database, approvals), Performer()
    store = approvals._store_result
    attempts = 0

    async def flaky(*args: Any) -> Any:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("statement", {}, Exception("connection lost"))
        return await store(*args)

    monkeypatch.setattr(approvals, "_store_result", flaky)
    assert await approvals.execute_once(info.id, performer) == "executed"
    assert (attempts, len(performer.calls)) == (2, 1)


async def test_the_result_survives_a_longer_database_outage(
    database: Database, approvals: ApprovalService, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service_module, "_MAX_SAVE_PAUSE_SECONDS", 0.01)
    info, performer = await _approved(database, approvals), Performer()
    store = approvals._store_result
    attempts = 0

    async def unavailable(*args: Any) -> Any:
        nonlocal attempts
        attempts += 1
        if attempts <= 20:
            raise OperationalError("statement", {}, Exception("connection refused"))
        return await store(*args)

    monkeypatch.setattr(approvals, "_store_result", unavailable)
    assert await approvals.execute_once(info.id, performer) == "executed"
    execution = (await approvals.get(info.id, _decider())).execution
    assert execution is not None
    assert (execution.external_id, len(performer.calls)) == ("T-1", 1)


async def test_without_a_saved_result_the_outcome_is_unknown(
    database: Database, fast: ApprovalService, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service_module, "_MAX_SAVE_PAUSE_SECONDS", 0.01)
    info, performer = await _approved(database, fast), Performer()

    async def unavailable(*_args: Any) -> Any:
        raise OperationalError("statement", {}, Exception("connection refused"))

    monkeypatch.setattr(fast, "_store_result", unavailable)
    with pytest.raises(OperationalError):
        await fast.execute_once(info.id, performer)
    assert await fast.execute_once(info.id, performer) == "unknown"
    assert len(performer.calls) == 1


async def _execute_with_overdue_claim(
    database: Database,
    approvals: ApprovalService,
    info: ApprovalInfo,
    then: Callable[[], Awaitable[None]],
) -> Performer:
    """The claim runs out during the call; `then` runs before the late result arrives."""

    async def overdue(action: ApprovedAction) -> None:
        await _sql(
            database,
            "UPDATE approvals.executions SET deadline_at = clock_timestamp()"
            " WHERE approval_id = :id",
            action.approval_id,
        )
        assert await approvals.close_overdue_executions() == 1
        await then()

    performer = Performer(before=overdue)
    await approvals.execute_once(info.id, performer)
    assert len(performer.calls) == 1
    return performer


async def test_late_result_replaces_an_unknown_outcome(
    database: Database, approvals: ApprovalService
) -> None:
    info = await _approved(database, approvals)

    async def settle() -> None:
        (seen,) = await approvals.list_unsettled()
        assert seen.final_outcome == "unknown"
        async with database.transaction() as session:
            assert await approvals.settle(session, seen)
        assert await approvals.list_unsettled() == []

    await _execute_with_overdue_claim(database, approvals, info, settle)
    (unsettled,) = await approvals.list_unsettled()
    assert unsettled.final_outcome == "executed"
    assert [event[0] for event in (await _events(database, info))[2:]] == [
        "execution.started",
        "execution.unknown",
        "execution.executed",
    ]


async def test_late_result_never_replaces_a_resolution(
    database: Database, approvals: ApprovalService
) -> None:
    info = await _approved(database, approvals)

    async def resolve() -> None:
        request = ResolutionRequest(resolution="not_executed", reason="no ticket found")
        await approvals.resolve(info.id, _decider(), request)

    await _execute_with_overdue_claim(database, approvals, info, resolve)
    execution = (await approvals.get(info.id, _decider())).execution
    assert execution is not None
    assert (execution.final_outcome, execution.external_id) == ("not_executed", None)
    assert (execution.late_outcome, execution.late_external_id) == ("executed", "T-1")
    assert (await _events(database, info))[-1] == ("execution.late_result", "executed")


def test_claim_must_outlast_the_call(migrated: Settings) -> None:
    limits = {"execution_timeout_seconds": 40.0, "execution_claim_seconds": 40.0}
    with pytest.raises(ValueError, match="execution_claim_seconds"):
        ApprovalService(Database(database_url(migrated)), migrated.model_copy(update=limits))


# ----- resolution ---------------------------------------------------------------------


async def test_resolution_is_stored_once(database: Database, approvals: ApprovalService) -> None:
    info, decider = await _unknown(database, approvals), _decider()
    request = ResolutionRequest(resolution="executed", reason="found it", external_id="T-7")
    resolved = await approvals.resolve(info.id, decider, request)
    assert resolved.execution is not None
    assert resolved.execution.outcome == "unknown"
    assert resolved.execution.final_outcome == "executed"
    assert resolved.execution.external_id == "T-7"
    assert await approvals.resolve(info.id, decider, request) == resolved
    other = ResolutionRequest(resolution="not_executed", reason="found it")
    with pytest.raises(ApprovalConflictError, match="already_resolved"):
        await approvals.resolve(info.id, decider, other)
    assert (await _events(database, info))[-1] == ("execution.resolved", "confirmed_executed")


async def test_resolution_needs_an_unknown_outcome_and_the_waiting_period(
    database: Database, approvals: ApprovalService
) -> None:
    request = ResolutionRequest(resolution="not_executed", reason="checked")
    executed = await _approved(database, approvals)
    with pytest.raises(ApprovalConflictError, match="not_unknown"):
        await approvals.resolve(executed.id, _decider(), request)
    await approvals.execute_once(executed.id, Performer())
    with pytest.raises(ApprovalConflictError, match="not_unknown"):
        await approvals.resolve(executed.id, _decider(), request)

    unknown = await _approved(database, approvals)
    result = PerformResult(outcome="unknown", code="upstream_error")
    await approvals.execute_once(unknown.id, Performer(result))
    with pytest.raises(ApprovalConflictError, match="too_early"):
        await approvals.resolve(unknown.id, _decider(), request)


@pytest.mark.parametrize(
    "request_",
    [
        ResolutionRequest(resolution="executed", reason="no ID"),
        ResolutionRequest(resolution="executed", reason="bad ID", external_id="../T-1"),
        ResolutionRequest(resolution="not_executed", reason="with ID", external_id="T-1"),
        ResolutionRequest(resolution="not_executed", reason="  "),
        ResolutionRequest(resolution="not_executed", reason="x" * 2_001),
    ],
    ids=lambda request: request.reason[:10],
)
async def test_invalid_resolutions_are_rejected(
    database: Database, approvals: ApprovalService, request_: ResolutionRequest
) -> None:
    info = await _unknown(database, approvals)
    with pytest.raises(InvalidActionError):
        await approvals.resolve(info.id, _decider(), request_)


# ----- follow-up work -----------------------------------------------------------------


async def test_open_list_and_settling(database: Database, approvals: ApprovalService) -> None:
    pending, approved = await _create(database, approvals), await _approved(database, approvals)
    unknown = await _unknown(database, approvals)
    rejected = await _create(database, approvals)
    await approvals.decide(
        rejected.id, _decider(), Decision(kind="reject", fingerprint=rejected.fingerprint)
    )
    open_ids = {info.id for info in await approvals.list_approvals(_decider())}
    assert open_ids == {pending.id, approved.id, unknown.id}
    assert len(await approvals.list_approvals(_decider(), "all")) == 4

    unsettled = {seen.id: seen for seen in await approvals.list_unsettled()}
    assert set(unsettled) == {approved.id, unknown.id, rejected.id}
    seen = unsettled[unknown.id]
    request = ResolutionRequest(resolution="not_executed", reason="checked")
    await approvals.resolve(unknown.id, _decider(), request)
    async with database.transaction() as session:
        assert not await approvals.settle(session, seen)
        assert await approvals.settle(session, unsettled[rejected.id])
        assert not await approvals.settle(session, unsettled[rejected.id])


async def test_events_contain_no_content(database: Database, approvals: ApprovalService) -> None:
    info = await _unknown(database, approvals)
    request = ResolutionRequest(resolution="executed", reason=SECRET_TEXT, external_id="T-99")
    await approvals.resolve(info.id, _decider(), request)
    events = str(await AuditService(database).list_events(info.case_id, ["support"]))
    for content in (SECRET_TEXT, "T-99", info.fingerprint, info.reason):
        assert content not in events


# ----- after a restore ----------------------------------------------------------------


async def test_after_a_restore_nothing_open_can_write_twice(
    database: Database, approvals: ApprovalService
) -> None:
    """Decisions 0021, 0043: what happened after the backup is unknown."""
    pending = await _create(database, approvals)
    approved = await _approved(database, approvals)
    executed = await _approved(database, approvals)
    assert await approvals.execute_once(executed.id, Performer()) == "executed"

    assert await approvals.settle_after_restore() == (1, 1)

    decider = _decider()
    assert (await approvals.get(pending.id, decider)).status == "cancelled"
    assert ("approval.cancelled", "restored") in await _events(database, pending)
    clarify = (await approvals.get(approved.id, decider)).execution
    assert clarify is not None
    assert (clarify.outcome, clarify.outcome_code) == ("unknown", "restored")
    assert ("execution.unknown", "restored") in await _events(database, approved)
    # The action is never performed: the execution exists.
    performer = Performer()
    assert await approvals.execute_once(approved.id, performer) == "unknown"
    assert performer.calls == []
    # Nothing runs any more, so a person may clarify it at once.
    checked = ResolutionRequest(resolution="not_executed", reason="checked after the restore")
    resolved = (await approvals.resolve(approved.id, decider, checked)).execution
    assert resolved is not None
    assert resolved.resolution == "not_executed"
    done = (await approvals.get(executed.id, decider)).execution
    assert done is not None
    assert done.outcome == "executed"
    # A second run finds nothing more.
    assert await approvals.settle_after_restore() == (0, 0)
