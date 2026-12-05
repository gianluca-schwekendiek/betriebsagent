"""Crashes with SIGKILL at every critical point: an approved action is sent at most once.

The process under test uses the real DBOS engine, the test databases and the real connector. Only
n8n is replaced, by a server in this process that counts every write request.
"""

import asyncio
import json
import os
import signal
import sys
import threading
import time
import uuid
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text

from app.approvals.interface import ApprovalInfo, ApprovalService, Decision
from app.audit.interface import AuditService
from app.core.db import Database, database_url, owner_database_url
from app.core.settings import Settings
from app.workflows.dbos_engine import migrate_system_database
from app.workflows.interface import CaseInfo, CaseService
from app.workflows.runtime import execute_id
from tests.integration.fakes import FakeModel
from tests.integration.helpers import ROOT, wait_until
from tests.integration.world import DECIDER, REQUEST

pytestmark = pytest.mark.anyio

WORKFLOW_DATABASE = os.environ.get("WORKFLOW_DB_NAME_TEST", "business_agent_dbos_test")
PROCESS_TIMEOUT_SECONDS = 60.0
CRASH_APP = ("-m", "tests.integration.crash_app")


class TestN8n:
    """Answers like the write pipeline of the mock tickets and counts the write requests."""

    __test__ = False

    def __init__(self) -> None:
        self.ready = True
        self.refused = 0
        self.writes: list[dict[str, Any]] = []
        self.write_received = threading.Event()
        # Set: answer immediately. Cleared: hold the answer to a write.
        self.answer = threading.Event()
        self.answer.set()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                status, body = outer.respond(json.loads(self.rfile.read(length)))
                data = json.dumps(body).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # the process was killed and no longer listens

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                """No output."""

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def respond(self, request: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if not self.ready:
            self.refused += 1
            return 404, {"message": "webhook not registered"}
        if request == {}:
            return 400, {"error": "invalid_request"}
        self.writes.append(request)
        number = len(self.writes)
        self.write_received.set()
        self.answer.wait(PROCESS_TIMEOUT_SECONDS)
        ticket = request["params"] | {
            "source_system": "mock-tickets",
            "external_id": f"T-{number}",
            "synced_at": "2026-11-30T10:00:00Z",
            "status": "open",
            "assignee": None,
            "comments": [],
        }
        return 200, {"items": [ticket]}

    def close(self) -> None:
        self.answer.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()


@dataclass
class Stack:
    """The databases, n8n and the processes of one test."""

    database: Database
    settings: Settings
    n8n: TestN8n
    log_dir: Path
    timeout_seconds: float = 1.0
    claim_seconds: float = 2.0

    def __post_init__(self) -> None:
        self.approvals = ApprovalService(self.database, self.settings)
        self.cases = CaseService(self.database, self.approvals, FakeModel())
        self.started_file = self.log_dir / "started"

    async def spawn(
        self, crash_at: str = "", command: Sequence[str] = CRASH_APP
    ) -> asyncio.subprocess.Process:
        self.started_file.unlink(missing_ok=True)
        environment = {
            **os.environ,
            "APP_ENV": "test",
            "DB_NAME": self.settings.db_name,
            "WORKFLOW_DB_NAME": WORKFLOW_DATABASE,
            "N8N_BASE_URL": self.n8n.url,
            "DISPATCHER_INTERVAL_SECONDS": "0.1",
            "EXECUTION_TIMEOUT_SECONDS": str(self.timeout_seconds),
            "EXECUTION_CLAIM_SECONDS": str(self.claim_seconds),
            "CRASH_AT": crash_at,
            "STARTED_FILE": str(self.started_file),
            # The test n8n counts every request as a write; the knowledge sync would read tickets.
            "KNOWLEDGE_SYNC_ENABLED": "false",
        }
        log = (self.log_dir / f"{crash_at or 'process'}-{uuid.uuid4().hex}.log").open("wb")
        with log:
            return await asyncio.create_subprocess_exec(
                sys.executable,
                *command,
                env=environment,
                stdout=log,
                stderr=log,
            )

    def logs(self) -> str:
        files = sorted(self.log_dir.glob("*.log"))
        return "\n".join(file.read_text(encoding="utf-8") for file in files)

    async def crash(self, point: str) -> None:
        """Run a process until it kills itself at this point."""
        process = await self.spawn(point)
        try:
            async with asyncio.timeout(PROCESS_TIMEOUT_SECONDS):
                code = await process.wait()
        finally:
            await _kill(process)
        assert code == -signal.SIGKILL, self.logs()

    @asynccontextmanager
    async def running(self) -> AsyncIterator[asyncio.subprocess.Process]:
        """A normal process that is killed with SIGKILL at the end.

        It has finished a round of the dispatcher, so a check never passes just because the
        process has not started yet.
        """
        process = await self.spawn()

        async def started() -> bool:
            assert process.returncode is None, self.logs()
            return self.started_file.exists()

        try:
            await wait_until(started, PROCESS_TIMEOUT_SECONDS)
            yield process
            assert process.returncode in {None, 0}, self.logs()
        finally:
            await _kill(process)

    async def terminate(self, process: asyncio.subprocess.Process) -> float:
        """Stop a process with SIGTERM and return the seconds it needed."""
        started = time.monotonic()
        process.terminate()
        async with asyncio.timeout(PROCESS_TIMEOUT_SECONDS):
            assert await process.wait() == 0, self.logs()
        return time.monotonic() - started

    async def create(self) -> CaseInfo:
        return await self.cases.create(
            user_id=uuid.uuid4(), request_id=uuid.uuid4(), area="support", text=REQUEST
        )

    async def case(self, case: CaseInfo) -> CaseInfo:
        return await self.cases.get(case.id, ["support"])

    async def wait_for(self, case: CaseInfo, status: str) -> None:
        async def reached() -> bool:
            return (await self.case(case)).status == status

        await wait_until(reached, PROCESS_TIMEOUT_SECONDS)

    async def approval(self, case: CaseInfo) -> ApprovalInfo:
        (approval,) = await self.approvals.list_for_case(case.id, DECIDER)
        return approval

    async def approve(self, case: CaseInfo) -> ApprovalInfo:
        approval = await self.approval(case)
        decision = Decision(kind="approve", fingerprint=approval.fingerprint)
        return await self.approvals.decide(approval.id, DECIDER, decision)

    async def waiting(self) -> CaseInfo:
        """A case whose approval is pending. The process that proposed it was killed."""
        case = await self.create()
        async with self.running():
            await self.wait_for(case, "waiting")
        return case

    async def events(self, case: CaseInfo) -> list[str]:
        events = await AuditService(self.database).list_events(case.id, ["support"])
        return [event.kind for event in events]

    async def check_final_state(self, case: CaseInfo, status: str, writes: int) -> None:
        """The state after one more restart: nothing is sent or recorded again."""
        events = await self.events(case)
        async with self.running():
            await asyncio.sleep(1.0)
            await self.wait_for(case, status)
        assert len(self.n8n.writes) == writes, self.logs()
        assert await self.events(case) == events
        for kind in ("case.created", "approval.requested", "case.waiting", "approval.decided"):
            assert events.count(kind) == 1, kind
        assert events.count("execution.started") == 1


async def _kill(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        process.kill()
    await process.wait()


@pytest.fixture
def n8n() -> Iterator[TestN8n]:
    server = TestN8n()
    yield server
    server.close()


@pytest.fixture
def stack(database: Database, migrated: Settings, n8n: TestN8n, tmp_path: Path) -> Stack:
    assert WORKFLOW_DATABASE.endswith("_test")
    settings = Settings(app_env="test", workflow_db_name=WORKFLOW_DATABASE)
    # Only the owner may drop the schema; the stack itself runs as app.
    engine = create_engine(owner_database_url(settings, database=WORKFLOW_DATABASE))
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS dbos CASCADE"))
    engine.dispose()
    migrate_system_database(settings)
    return Stack(database, migrated, n8n, tmp_path)


# ----- SIGKILL ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "point", ["case_found", "agent_running", "model_responded", "proposal_saved"]
)
async def test_crash_during_the_proposal(stack: Stack, point: str) -> None:
    case = await stack.create()
    await stack.crash(point)
    async with stack.running():
        await stack.wait_for(case, "waiting")
        assert stack.n8n.writes == []
        await stack.approve(case)
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)


@pytest.mark.parametrize("point", ["decision_found", "workflow_started", "before_claim"])
async def test_crash_after_the_decision_and_before_the_claim(stack: Stack, point: str) -> None:
    case = await stack.waiting()
    await stack.approve(case)
    await stack.crash(point)
    assert stack.n8n.writes == []
    assert (await stack.approval(case)).execution is None
    async with stack.running():
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)


async def test_restart_before_the_claim_checks_n8n_again(stack: Stack) -> None:
    """Otherwise, a restart while n8n is still starting would use up the only attempt."""
    case = await stack.waiting()
    await stack.approve(case)
    await stack.crash("before_claim")
    stack.n8n.ready = False

    async def checked_twice() -> bool:
        return stack.n8n.refused >= 2

    async with stack.running():
        await wait_until(checked_twice, PROCESS_TIMEOUT_SECONDS)
        assert (await stack.approval(case)).execution is None
        stack.n8n.ready = True
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)


async def test_proposal_is_handed_over_after_too_many_crashes(stack: Stack) -> None:
    recoveries = stack.settings.proposal_max_recoveries
    assert recoveries == 3
    case = await stack.create()
    # The first run and all allowed recoveries reach the model call.
    for _ in range(1 + recoveries):
        await stack.crash("agent_running")
    async with stack.running():
        await stack.wait_for(case, "needs_human")
    assert (await stack.case(case)).code == "workflow_failed"
    assert "model.called" not in await stack.events(case)


@pytest.mark.parametrize(("point", "writes"), [("claimed", 0), ("response_received", 1)])
async def test_crash_between_claim_and_result_is_unclear(
    stack: Stack, point: str, writes: int
) -> None:
    case = await stack.waiting()
    await stack.approve(case)
    await stack.crash(point)
    assert len(stack.n8n.writes) == writes
    async with stack.running():
        await stack.wait_for(case, "unclear")
    await stack.check_final_state(case, "unclear", writes=writes)


async def test_crash_after_sending_and_before_the_response_is_unclear(stack: Stack) -> None:
    stack.n8n.answer.clear()
    stack.timeout_seconds, stack.claim_seconds = 20.0, 25.0
    case = await stack.waiting()
    await stack.approve(case)
    async with stack.running():
        received = await asyncio.to_thread(stack.n8n.write_received.wait, PROCESS_TIMEOUT_SECONDS)
        assert received, stack.logs()
    stack.n8n.answer.set()
    async with stack.database.transaction() as session:
        await session.execute(
            text("UPDATE approvals.executions SET deadline_at = clock_timestamp()")
        )
    async with stack.running():
        await stack.wait_for(case, "unclear")
    await stack.check_final_state(case, "unclear", writes=1)


@pytest.mark.parametrize("point", ["result_saved", "step_stored", "before_settle"])
async def test_crash_after_the_result_is_saved(stack: Stack, point: str) -> None:
    case = await stack.waiting()
    await stack.approve(case)
    await stack.crash(point)
    assert len(stack.n8n.writes) == 1
    async with stack.running():
        await stack.wait_for(case, "completed")
    execution = (await stack.approval(case)).execution
    assert execution is not None
    assert (execution.outcome, execution.external_id) == ("executed", "T-1")
    await stack.check_final_state(case, "completed", writes=1)


async def test_approval_survives_many_restarts(stack: Stack) -> None:
    case = await stack.waiting()
    for _ in range(5):
        async with stack.running():
            await asyncio.sleep(0.5)
        assert (await stack.case(case)).status == "waiting"
    assert stack.n8n.writes == []
    async with stack.running():
        await stack.approve(case)
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)


# ----- SIGTERM ------------------------------------------------------------------------


async def _workflow_started(stack: Stack, approval: ApprovalInfo) -> None:
    engine = create_engine(database_url(stack.settings, database=WORKFLOW_DATABASE))
    query = text("SELECT status FROM dbos.workflow_status WHERE workflow_uuid = :id")

    async def started() -> bool:
        with engine.connect() as connection:
            parameters = {"id": execute_id(approval.id)}
            return connection.execute(query, parameters).scalar() == "PENDING"

    try:
        await wait_until(started, PROCESS_TIMEOUT_SECONDS)
    finally:
        engine.dispose()


async def test_graceful_stop_while_waiting_for_a_decision(stack: Stack) -> None:
    case = await stack.create()
    async with stack.running() as process:
        await stack.wait_for(case, "waiting")
        assert await stack.terminate(process) < 10
    async with stack.running():
        await stack.approve(case)
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)


async def test_graceful_stop_while_waiting_for_n8n_uses_no_attempt(stack: Stack) -> None:
    case = await stack.waiting()
    stack.n8n.ready = False
    approval = await stack.approve(case)
    async with stack.running() as process:
        await _workflow_started(stack, approval)
        assert await stack.terminate(process) < 10
    assert (await stack.approval(case)).execution is None
    stack.n8n.ready = True
    async with stack.running():
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)


async def test_graceful_stop_lets_a_running_write_finish(stack: Stack) -> None:
    stack.n8n.answer.clear()
    stack.timeout_seconds, stack.claim_seconds = 20.0, 25.0
    case = await stack.waiting()
    await stack.approve(case)
    async with stack.running() as process:
        received = await asyncio.to_thread(stack.n8n.write_received.wait, PROCESS_TIMEOUT_SECONDS)
        assert received, stack.logs()
        stop = asyncio.create_task(stack.terminate(process))
        await asyncio.sleep(1.0)
        assert not stop.done()
        stack.n8n.answer.set()
        assert await stop < 15
    execution = (await stack.approval(case)).execution
    assert execution is not None
    assert execution.outcome == "executed"
    async with stack.running():
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)


def _api_command() -> list[str]:
    """The command of the API container, on a free local port."""
    lines = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8").splitlines()
    api = 'CMD ["uvicorn", "app.main:app"'
    (command,) = [line.removeprefix("CMD ") for line in lines if line.startswith(api)]
    arguments: list[str] = json.loads(command)
    assert arguments[0] == "uvicorn"
    arguments[arguments.index("--host") + 1] = "127.0.0.1"
    arguments[arguments.index("--port") + 1] = "0"
    return ["-m", *arguments]


async def test_the_real_api_lets_a_running_write_finish(stack: Stack) -> None:
    """Uvicorn with the options of the container and the whole lifespan of the API."""
    stack.n8n.answer.clear()
    stack.timeout_seconds, stack.claim_seconds = 20.0, 25.0
    case = await stack.waiting()
    await stack.approve(case)
    process = await stack.spawn(command=_api_command())
    try:
        received = await asyncio.to_thread(stack.n8n.write_received.wait, PROCESS_TIMEOUT_SECONDS)
        assert received, stack.logs()
        process.terminate()
        await asyncio.sleep(1.0)
        assert process.returncode is None, stack.logs()
        stack.n8n.answer.set()
        async with asyncio.timeout(15):
            code = await process.wait()
    finally:
        await _kill(process)
    # After a clean shutdown, uvicorn ends itself with the signal it received.
    assert code in {0, -signal.SIGTERM}, stack.logs()
    assert "Application shutdown complete." in stack.logs()
    execution = (await stack.approval(case)).execution
    assert execution is not None
    assert (execution.outcome, execution.external_id) == ("executed", "T-1")
    async with stack.running():
        await stack.wait_for(case, "completed")
    await stack.check_final_state(case, "completed", writes=1)
