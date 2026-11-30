"""Cases, processes and dispatcher, with a replaced engine, model and write pipeline."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import pytest
from sqlalchemy import text

from app.agent.interface import AgentResult, ProposedAction
from app.api.interface import create_app
from app.approvals.interface import (
    ApprovalInfo,
    ApprovalService,
    Decider,
    Decision,
    DecisionKind,
    ResolutionRequest,
)
from app.audit.interface import AuditService
from app.connectors.interface import (
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    PipelineError,
    WriteNotExecutedError,
    WriteOutcomeUnknownError,
)
from app.core.db import Database
from app.core.settings import Settings
from app.workflows import runtime as runtime_module
from app.workflows.execution import ActionExecutor
from app.workflows.interface import (
    MAX_REQUEST_LENGTH,
    CaseConflictError,
    CaseInfo,
    CaseNotFoundError,
    InvalidRequestTextError,
    WorkflowRuntime,
)
from app.workflows.runtime import execute_id, propose_id
from tests.integration.fakes import PROPOSAL, PROPOSAL_ARGS, FakeEngine, FakeModel, FakeWriter
from tests.integration.helpers import wait_until

pytestmark = pytest.mark.anyio

SECRET_TEXT = "content-that-must-not-leak"
REQUEST = "Der Drucker druckt nicht."
DECIDER = Decider(user_id=uuid.uuid4(), roles=frozenset({"employee"}), areas=frozenset({"support"}))


class World:
    """One runtime with replaced parts. `step` does what the dispatcher does regularly."""

    def __init__(self, database: Database, settings: Settings) -> None:
        self.database = database
        self.settings = settings
        self.engine = FakeEngine()
        self.model = FakeModel()
        self.writer = FakeWriter()
        self.approvals = ApprovalService(database, settings)
        executor = ActionExecutor(settings, self.writer.open)
        self.runtime = WorkflowRuntime(
            database, settings, self.approvals, self.model, self.engine, executor=executor
        )

    async def launch(self) -> None:
        """Start the engine without the background task, so every step is explicit."""
        await self.runtime.start()
        assert self.runtime._dispatcher is not None
        self.runtime._dispatcher.cancel()

    async def step(self) -> None:
        await self.runtime.dispatch_once()
        await self.engine.finish()
        await self.runtime.dispatch_once()

    async def create(self, request: str = REQUEST) -> CaseInfo:
        return await self.runtime.cases.create(
            user_id=uuid.uuid4(), request_id=uuid.uuid4(), area="support", text=request
        )

    async def case(self, case: CaseInfo) -> CaseInfo:
        return await self.runtime.cases.get(case.id, ["support"])

    async def approval(self, case: CaseInfo) -> ApprovalInfo:
        (approval,) = await self.approvals.list_for_case(case.id, DECIDER)
        return approval

    async def decide(self, case: CaseInfo, kind: DecisionKind = "approve") -> ApprovalInfo:
        approval = await self.approval(case)
        decision = Decision(kind=kind, fingerprint=approval.fingerprint)
        return await self.approvals.decide(approval.id, DECIDER, decision)

    async def proposed(self) -> CaseInfo:
        case = await self.create()
        await self.step()
        assert (await self.case(case)).status == "waiting"
        return case

    async def sql(self, statement: str, **values: Any) -> None:
        async with self.database.transaction() as session:
            await session.execute(text(statement), values)

    async def wait_for(self, case: CaseInfo, status: str) -> None:
        async def reached() -> bool:
            self.runtime.wake()
            return (await self.case(case)).status == status

        await wait_until(reached)

    async def events(self, case: CaseInfo) -> list[tuple[str, str | None]]:
        events = await AuditService(self.database).list_events(case.id, ["support"])
        return [(event.kind, event.code) for event in events]


@pytest.fixture
async def world(database: Database, migrated: Settings) -> AsyncIterator[World]:
    world = World(database, migrated)
    await world.launch()
    yield world
    await world.engine.shutdown()


# ----- requests -----------------------------------------------------------------------


async def test_same_request_creates_one_case(world: World) -> None:
    values: dict[str, Any] = {"user_id": uuid.uuid4(), "request_id": uuid.uuid4()}
    cases = world.runtime.cases
    created = await asyncio.gather(
        *(cases.create(**values, area="support", text=REQUEST) for _ in range(5))
    )
    assert len({case.id for case in created}) == 1
    with pytest.raises(CaseConflictError):
        await cases.create(**values, area="support", text="Anderer Text")
    other_user = values | {"user_id": uuid.uuid4()}
    assert (await cases.create(**other_user, area="support", text=REQUEST)).id != created[0].id
    assert await world.events(created[0]) == [("case.created", None)]


@pytest.mark.parametrize("request_text", ["", " \n", "a" * (MAX_REQUEST_LENGTH + 1), "a\x00b"])
async def test_invalid_requests_are_rejected(world: World, request_text: str) -> None:
    with pytest.raises(InvalidRequestTextError):
        await world.create(request_text)


async def test_cases_are_filtered_by_area(world: World) -> None:
    case = await world.create()
    assert [found.id for found in await world.runtime.cases.list_cases(["support"])] == [case.id]
    assert await world.runtime.cases.list_cases(["finance"]) == []
    with pytest.raises(CaseNotFoundError):
        await world.runtime.cases.get(case.id, ["finance"])


# ----- the whole process --------------------------------------------------------------


async def test_write_waits_for_approval_and_runs_once(world: World) -> None:
    case = await world.proposed()
    for _ in range(3):
        await world.step()
    assert world.writer.writes == []

    await world.decide(case)
    for _ in range(3):
        await world.step()
    ((system, draft),) = world.writer.writes
    assert (system, draft.model_dump()) == ("mock-tickets", PROPOSAL_ARGS)
    done = await world.case(case)
    assert (done.status, done.code, done.model) == ("completed", "executed", "fake")
    assert done.closed_at is not None
    execution = (await world.approval(case)).execution
    assert execution is not None
    assert execution.external_id == "T-1"
    assert await world.events(case) == [
        ("case.created", None),
        ("model.called", "ok"),
        ("approval.requested", "create_ticket"),
        ("case.waiting", "approval_requested"),
        ("approval.decided", "approved"),
        ("execution.started", "create_ticket"),
        ("execution.executed", "ok"),
        ("case.completed", "executed"),
    ]


async def test_answer_needs_no_approval(world: World) -> None:
    world.model.result = AgentResult(
        outcome="answer", code="ok", model="fake", text="Das weiß\x00 ich nicht."
    )
    case = await world.create()
    await world.step()
    done = await world.case(case)
    assert (done.status, done.answer_text) == ("completed", "Das weiß ich nicht.")
    assert await world.approvals.list_for_case(case.id, DECIDER) == []


@pytest.mark.parametrize(
    ("result", "code"),
    [
        (AgentResult(outcome="needs_human", code="limit_reached", model="fake"), "limit_reached"),
        (
            replace(
                PROPOSAL,
                proposal=ProposedAction(
                    action="create_ticket",
                    args=PROPOSAL_ARGS | {"category": "not allowed"},
                    reason="",
                ),
            ),
            "invalid_proposal",
        ),
        (
            replace(PROPOSAL, proposal=ProposedAction(action="delete_ticket", args={}, reason="")),
            "invalid_proposal",
        ),
        (ValueError(SECRET_TEXT), "agent_error"),
    ],
    ids=["limit", "invalid_arguments", "unknown_action", "error"],
)
async def test_unusable_results_are_handed_over(
    world: World, caplog: pytest.LogCaptureFixture, result: AgentResult | Exception, code: str
) -> None:
    caplog.set_level(logging.DEBUG)
    world.model.result = result
    case = await world.create()
    await world.step()
    done = await world.case(case)
    assert (done.status, done.code) == ("needs_human", code)
    assert await world.approvals.list_for_case(case.id, DECIDER) == []
    assert SECRET_TEXT not in caplog.text


async def test_rejected_and_expired_proposals_are_handed_over(world: World) -> None:
    rejected, expired = await world.proposed(), await world.proposed()
    await world.decide(rejected, "reject")
    await world.sql(
        "UPDATE approvals.approvals SET expires_at = clock_timestamp() WHERE case_id = :id",
        id=expired.id,
    )
    await world.step()
    for case, code in ((rejected, "rejected"), (expired, "expired")):
        done = await world.case(case)
        assert (done.status, done.code) == ("needs_human", code)
    assert world.writer.writes == []


async def test_result_is_stored_only_once(world: World) -> None:
    case = await world.create()
    results = await asyncio.gather(*(world.runtime.cases.run_agent(case.id) for _ in range(3)))
    assert results == ["waiting"] * 3
    calls = len(world.model.requests)
    assert await world.runtime.cases.run_agent(case.id) == "waiting"
    assert len(world.model.requests) == calls
    assert len(await world.approvals.list_for_case(case.id, DECIDER)) == 1
    events = await world.events(case)
    # Every model call stays visible, the result exists once.
    assert events.count(("model.called", "ok")) == calls
    assert events.count(("case.waiting", "approval_requested")) == 1
    assert await world.runtime.cases.run_agent(uuid.uuid4()) == "deleted"


# ----- execution ----------------------------------------------------------------------


async def test_waiting_for_n8n_uses_no_attempt(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime_module, "_READY_POLL_SECONDS", 0.01)
    case = await world.proposed()
    world.writer.ready = False
    await world.decide(case)
    await world.runtime.dispatch_once()

    async def checked_often() -> bool:
        return world.writer.ready_checks >= 3

    await wait_until(checked_often)
    assert (await world.approval(case)).execution is None
    assert world.writer.writes == []

    world.writer.ready = True
    await world.step()
    assert len(world.writer.writes) == 1
    assert (await world.case(case)).status == "completed"


async def test_action_is_blocked_if_n8n_is_not_ready_in_time(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime_module, "_READY_POLL_SECONDS", 0.01)
    case = await world.proposed()
    world.writer.ready = False
    await world.decide(case)
    await world.runtime.dispatch_once()
    await world.sql(
        "UPDATE approvals.approvals SET execute_until = clock_timestamp() WHERE case_id = :id",
        id=case.id,
    )
    await world.step()
    world.writer.ready = True
    await world.step()
    done = await world.case(case)
    assert (done.status, done.code) == ("needs_human", "not_executed")
    assert world.writer.writes == []
    assert ("execution.blocked", "execution_expired") in await world.events(case)


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (NotFoundError(SECRET_TEXT), "needs_human", "not_found"),
        (InvalidRequestError(SECRET_TEXT), "needs_human", "invalid_request"),
        (WriteNotExecutedError(SECRET_TEXT), "needs_human", "pipeline_not_available"),
        (WriteOutcomeUnknownError(SECRET_TEXT), "unclear", "no_valid_response"),
        (PipelineError(SECRET_TEXT), "unclear", "no_valid_response"),
        (ConnectorError(SECRET_TEXT), "unclear", "no_valid_response"),
        (RuntimeError(SECRET_TEXT), "unclear", "unexpected_error"),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else None,
)
async def test_only_proven_errors_mean_not_executed(
    world: World,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    status: str,
    code: str,
) -> None:
    caplog.set_level(logging.DEBUG)

    async def fail() -> None:
        raise error

    world.writer.before = fail
    case = await world.proposed()
    await world.decide(case)
    for _ in range(3):
        await world.step()
    assert len(world.writer.writes) == 1
    execution = (await world.approval(case)).execution
    assert execution is not None
    assert execution.outcome_code == code
    done = await world.case(case)
    assert (done.status, done.closed_at is None) == (status, status == "unclear")
    assert SECRET_TEXT not in caplog.text


@pytest.mark.parametrize(
    ("request_", "status"),
    [
        (
            ResolutionRequest(resolution="executed", reason="found", external_id="T-9"),
            "completed",
        ),
        (ResolutionRequest(resolution="not_executed", reason="not found"), "needs_human"),
    ],
    ids=["executed", "not_executed"],
)
async def test_a_resolution_closes_the_case_without_writing(
    world: World, request_: ResolutionRequest, status: str
) -> None:
    async def fail() -> None:
        raise WriteOutcomeUnknownError

    world.writer.before = fail
    case = await world.proposed()
    approval = await world.decide(case)
    await world.step()
    assert (await world.case(case)).status == "unclear"
    await world.sql("UPDATE approvals.executions SET deadline_at = clock_timestamp()")
    await world.approvals.resolve(approval.id, DECIDER, request_)
    for _ in range(2):
        await world.step()
    done = await world.case(case)
    assert (done.status, done.code) == (status, request_.resolution)
    assert len(world.writer.writes) == 1


# ----- dispatcher ---------------------------------------------------------------------


async def test_work_saved_before_a_restart_is_found(
    world: World, database: Database, migrated: Settings
) -> None:
    waiting, new = await world.proposed(), await world.create()
    await world.decide(waiting)

    restarted = World(database, migrated)
    await restarted.runtime.start()
    try:
        await restarted.wait_for(waiting, "completed")
        await restarted.wait_for(new, "waiting")
    finally:
        await restarted.runtime.stop()
    assert len(restarted.writer.writes) == 1
    assert restarted.model.requests == [REQUEST]


async def test_dispatcher_continues_after_an_error(
    world: World, database: Database, migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = World(database, migrated)
    expire_due, calls = other.approvals.expire_due, 0

    async def flaky() -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError(SECRET_TEXT)
        return await expire_due()

    monkeypatch.setattr(other.approvals, "expire_due", flaky)
    case = await world.create()
    await other.runtime.start()
    try:
        await other.wait_for(case, "waiting")
    finally:
        await other.runtime.stop()


@pytest.mark.parametrize("state", ["failed", "finished"])
async def test_agent_run_without_result_is_handed_over(world: World, state: Any) -> None:
    case = await world.create()
    world.engine.forced[propose_id(case.id)] = state
    await world.step()
    done = await world.case(case)
    assert (done.status, done.code) == ("needs_human", f"workflow_{state}")
    assert world.model.requests == []


async def test_stuck_execution_ends_without_writing(world: World) -> None:
    case = await world.proposed()
    approval = await world.decide(case)
    world.engine.forced[execute_id(approval.id)] = "failed"
    await world.step()
    assert (await world.case(case)).status == "waiting"
    await world.sql("UPDATE approvals.approvals SET execute_until = clock_timestamp()")
    await world.step()
    done = await world.case(case)
    assert (done.status, done.code) == ("needs_human", "not_executed")
    assert world.writer.writes == []


async def test_the_engine_never_sees_content(
    world: World, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(_case_id: uuid.UUID) -> str:
        raise ValueError(SECRET_TEXT)

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(world.runtime.cases, "run_agent", fail)
    case = await world.create()
    await world.step()
    error = world.engine.tasks[propose_id(case.id)].exception()
    assert error is not None
    assert str(error) == "propose"
    assert (error.__cause__, error.__context__) == (None, None)
    assert SECRET_TEXT not in caplog.text
    assert (await world.case(case)).code == "workflow_failed"


# ----- lifecycle ----------------------------------------------------------------------


async def test_stop_waits_for_a_running_write(world: World) -> None:
    started, finish = asyncio.Event(), asyncio.Event()

    async def wait() -> None:
        started.set()
        await finish.wait()

    world.writer.before = wait
    case = await world.proposed()
    await world.decide(case)
    await world.runtime.dispatch_once()
    await started.wait()
    stop = asyncio.create_task(world.runtime.stop())
    await asyncio.sleep(0.2)
    assert not stop.done()
    assert world.engine.is_running
    finish.set()
    await stop
    execution = (await world.approval(case)).execution
    assert execution is not None
    assert execution.outcome == "executed"


async def test_stop_gives_up_after_its_limit_and_never_writes_again(
    database: Database, migrated: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime_module, "_SAVE_SECONDS", -39.5)
    world = World(database, migrated)
    await world.launch()
    started = asyncio.Event()

    async def hang() -> None:
        started.set()
        await asyncio.Event().wait()

    world.writer.before = hang
    case = await world.proposed()
    await world.decide(case)
    await world.runtime.dispatch_once()
    await started.wait()
    async with asyncio.timeout(5):
        await world.runtime.stop()

    restarted = World(database, migrated)
    await restarted.launch()
    await world.sql("UPDATE approvals.executions SET deadline_at = clock_timestamp()")
    await restarted.step()
    assert (await restarted.case(case)).status == "unclear"
    assert (len(world.writer.writes), restarted.writer.writes) == (1, [])
    await restarted.engine.shutdown()


async def test_nothing_is_claimed_while_stopping(world: World) -> None:
    case = await world.proposed()
    approval = await world.decide(case)
    world.runtime._stopping = True
    execution = asyncio.create_task(world.runtime._execute_once(approval.id))
    await asyncio.sleep(0.2)
    assert not execution.done()
    execution.cancel()
    assert (await world.approval(case)).execution is None
    assert world.writer.writes == []


async def test_api_does_not_start_without_the_engine(
    database: Database, migrated: Settings
) -> None:
    class BrokenEngine(FakeEngine):
        async def launch(self, processes: Any) -> None:
            await super().launch(processes)
            raise RuntimeError("no engine")

    app = create_app(
        settings=migrated,
        database=database,
        engine=lambda _settings: BrokenEngine(),
        model_client=lambda _settings: FakeModel(),
    )

    async def start() -> None:
        async with app.router.lifespan_context(app):
            pytest.fail("the API must not start")

    with pytest.raises(RuntimeError, match="no engine"):
        await start()
