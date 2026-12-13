"""Processes, dispatcher and their lifecycle. Only the API process runs them."""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Coroutine
from typing import Any, Final

from sqlalchemy.exc import SQLAlchemyError

from app.agent.interface import ModelClient
from app.approvals.interface import (
    ApprovalNotFoundError,
    ApprovalService,
    ExecutionNotAllowedError,
    UnsettledApproval,
)
from app.connectors.interface import (
    ConnectionService,
    PipelineStatusStore,
    disable_recording,
    enable_recording,
    flush_recording,
)
from app.core.db import Database
from app.core.settings import CurrentSettings, Settings
from app.sandbox.interface import SandboxError, SandboxResult, SandboxRunner
from app.workflows.cases import AccessOf, CaseService, MailAccessOf, approval_ids
from app.workflows.engine import ProcessDefinition, RunStep, Step, WorkflowEngine
from app.workflows.execution import ActionExecutor
from app.workflows.invoices import InvoiceService
from app.workflows.mail import MailService

log = logging.getLogger("app.workflows")

PROPOSE: Final = "propose"
EXECUTE: Final = "execute"
# Incoming invoices (milestone 6): read, extract, check, propose.
INTAKE: Final = "intake"
_READY_POLL_SECONDS: Final = 2.0
# Added to the time limit of the external call, to store its result.
_SAVE_SECONDS: Final = 5.0
_EXECUTE_RECOVERIES: Final = 100


class StepFailedError(Exception):
    """A step failed. Only names the step: the engine stores and logs errors."""


def propose_id(case_id: uuid.UUID) -> str:
    return f"{PROPOSE}:{case_id}"


def execute_id(approval_id: uuid.UUID) -> str:
    return f"{EXECUTE}:{approval_id}"


def intake_id(case_id: uuid.UUID) -> str:
    return f"{INTAKE}:{case_id}"


class _NoSandbox:
    """Without a runner, no invoice file is read: a person takes over."""

    async def read_invoice(self, content: bytes) -> SandboxResult:
        del content
        raise SandboxError("no sandbox")


def _without_content(name: str, step: Step) -> Step:
    """Database errors can contain whole rows, so the engine must never see them."""

    async def run() -> str:
        try:
            return await step()
        except Exception as exc:
            log.error("step failed name=%s error=%s", name, type(exc).__name__)
        raise StepFailedError(name)

    return run


class WorkflowRuntime:
    """Starts workflows for saved cases and decisions.

    The database is the only queue: a missed wake-up or a crash delays work but never loses it.
    """

    def __init__(
        self,
        db: Database,
        settings: Settings,
        approvals: ApprovalService,
        model_client: ModelClient,
        engine: WorkflowEngine,
        *,
        executor: ActionExecutor | None = None,
        access_of: AccessOf | None = None,
        mail_access_of: MailAccessOf | None = None,
        sandbox: SandboxRunner | None = None,
        read_mailbox: bool = False,
        current: CurrentSettings | None = None,
    ) -> None:
        self.cases = CaseService(
            db,
            approvals,
            model_client,
            access_of,
            mail_access_of=mail_access_of,
            per_person_day=settings.agent_requests_per_person_day,
        )
        # `current`: the systems an admin chose (decision 0055).
        self.invoices = InvoiceService(
            db,
            settings,
            self.cases,
            approvals,
            model_client=model_client,
            sandbox=sandbox or _NoSandbox(),
            current=current,
        )
        self.cases.after_settle = self.invoices.after_settle
        # The page Mail (decision 0060).
        self.mail = MailService(self.cases, settings, db=db)
        # Every pipeline call of this process is recorded while the runtime runs (dashboard).
        self.pipelines = PipelineStatusStore(db)
        # Systems an admin connects on the page Pipelines (decision 0053).
        self.connections = ConnectionService(db, settings)
        self._approvals = approvals
        self._engine = engine
        self._executor = executor or ActionExecutor(settings, files=self.invoices.file)
        self._read_mailbox = read_mailbox
        self._mailbox_seconds = settings.mailbox_poll_seconds
        self._mailbox: asyncio.Task[None] | None = None
        self._interval_seconds = settings.dispatcher_interval_seconds
        self._proposal_recoveries = settings.proposal_max_recoveries
        self._stop_seconds = settings.execution_timeout_seconds + _SAVE_SECONDS
        # Starting and deleting workflows exclude each other, so a deletion leaves nothing behind.
        self._engine_lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._stopping = False
        self._executing = 0
        self._no_execution = asyncio.Event()
        self._no_execution.set()
        self._dispatcher: asyncio.Task[None] | None = None

    # ----- lifecycle ------------------------------------------------------------------

    async def start(self) -> None:
        enable_recording(self.pipelines)
        await self._engine.launch(
            [
                ProcessDefinition(
                    name=PROPOSE, run=self._propose, max_recoveries=self._proposal_recoveries
                ),
                ProcessDefinition(
                    name=EXECUTE, run=self._execute, max_recoveries=_EXECUTE_RECOVERIES
                ),
                ProcessDefinition(
                    name=INTAKE, run=self._intake, max_recoveries=self._proposal_recoveries
                ),
            ]
        )
        self._dispatcher = asyncio.create_task(self._dispatch_forever())
        if self._read_mailbox:
            self._mailbox = asyncio.create_task(self._read_mailbox_forever())

    async def stop(self) -> None:
        """Start nothing new, let a running external write finish, then stop the engine."""
        self._stopping = True
        for task in (self._dispatcher, self._mailbox):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        try:
            async with asyncio.timeout(self._stop_seconds):
                await self._no_execution.wait()
        except TimeoutError:
            # The outcome becomes "unknown" after its deadline; nothing is written again.
            log.warning("stopping during an execution")
        await self._engine.shutdown()
        await flush_recording()
        disable_recording()

    def wake(self) -> None:
        """Look for work now. Optional: the dispatcher also looks regularly."""
        self._wake.set()

    async def delete_case(self, case_id: uuid.UUID, code: str) -> None:
        """Delete a case with its approvals and workflow data; its events remain.

        Raises CaseDeletionBlockedError, also as long as an unknown outcome is not resolved. After
        a crash, the dispatcher finishes the deletion.
        """
        async with self._engine_lock:
            if await self.cases.start_deletion(case_id, code):
                await self._finish_deletion(case_id)

    async def _finish_deletion(self, case_id: uuid.UUID) -> None:
        await self._engine.delete(propose_id(case_id))
        await self._engine.delete(intake_id(case_id))
        for approval_id in approval_ids(case_id):
            await self._engine.delete(execute_id(approval_id))
        await self.cases.finish_deletion(case_id)

    # ----- processes ------------------------------------------------------------------

    async def _propose(self, run_step: RunStep, case_id: str) -> str:
        async def propose() -> str:
            return await self.cases.run_agent(uuid.UUID(case_id))

        return await run_step("propose", _without_content("propose", propose))

    async def _intake(self, run_step: RunStep, case_id: str) -> str:
        """Every step stores its result first, so after a restart a finished step is not
        repeated: no second model call for the same invoice."""
        case = uuid.UUID(case_id)
        code = ""
        for name, step in (
            ("read", self.invoices.read),
            ("extract", self.invoices.extract),
            ("check", self.invoices.check),
            ("propose", self.invoices.propose),
        ):

            async def run(step: Any = step) -> str:
                result: str = await step(case)
                return result

            code = await run_step(name, _without_content(name, run))
        self.wake()
        return code

    async def _execute(self, run_step: RunStep, approval_id: str) -> str:
        async def execute() -> str:
            return await self._execute_when_ready(uuid.UUID(approval_id))

        # A single step: the engine would not repeat a finished readiness check after a restart.
        outcome = await run_step("execute", _without_content("execute", execute))
        self.wake()
        return outcome

    async def _execute_when_ready(self, approval_id: uuid.UUID) -> str:
        """Database errors only delay the execution.

        Repeating is safe: if there is a claim, `execute_once` never calls the external system.
        """
        while True:
            try:
                await self._wait_until_ready(approval_id)
                return await self._execute_once(approval_id)
            except (SQLAlchemyError, OSError) as exc:
                # Only the type: the message could contain content.
                log.error(
                    "execution delayed approval_id=%s error=%s", approval_id, type(exc).__name__
                )
            await asyncio.sleep(_READY_POLL_SECONDS)

    async def _wait_until_ready(self, approval_id: uuid.UUID) -> None:
        """Wait without a claim, so a starting n8n does not use up the only attempt."""
        while True:
            system = await self._approvals.system_to_execute(approval_id)
            # None: there is nothing left to execute, and `execute_once` returns the reason.
            if system is None or await self._executor.is_ready(system):
                return
            await asyncio.sleep(_READY_POLL_SECONDS)

    async def _execute_once(self, approval_id: uuid.UUID) -> str:
        if self._stopping:
            # Wait for the cancellation by the engine; the workflow continues after the restart.
            await asyncio.Event().wait()
        self._executing += 1
        self._no_execution.clear()
        try:
            return await self._approvals.execute_once(approval_id, self._executor.perform)
        except ApprovalNotFoundError:
            return "deleted"
        except ExecutionNotAllowedError:
            return "not_allowed"
        finally:
            self._executing -= 1
            if self._executing == 0:
                self._no_execution.set()

    # ----- dispatcher -----------------------------------------------------------------

    async def _dispatch_forever(self) -> None:
        while True:
            self._wake.clear()
            try:
                await self.dispatch_once()
            except Exception as exc:  # try again later, for example after a database outage
                log.error("dispatcher failed error=%s", type(exc).__name__)
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(self._interval_seconds):
                    await self._wake.wait()

    async def dispatch_once(self) -> None:
        """Every part can be repeated safely."""
        await self._approvals.expire_due()
        await self._approvals.close_overdue_executions()
        await self._approvals.close_expired_approvals()
        async with self._engine_lock:
            for case_id in await self.cases.list_deleting():
                await self._separately(case_id, self._finish_deletion(case_id))
            for case_id in await self.cases.list_new():
                await self._separately(case_id, self._dispatch_case(case_id))
            for seen in await self._approvals.list_unsettled():
                await self._separately(seen.id, self._dispatch_approval(seen))

    async def _read_mailbox_forever(self) -> None:
        """The agent's mailbox, read regularly through the pipeline (milestone 6)."""
        while True:
            try:
                if await self.invoices.read_mailbox():
                    self.wake()
            except Exception as exc:  # try again later, for example while n8n starts
                log.warning("reading the mailbox failed error=%s", type(exc).__name__)
            await asyncio.sleep(self._mailbox_seconds)

    async def _separately(self, item_id: uuid.UUID, work: Coroutine[Any, Any, None]) -> None:
        """One failing item must not stop the others; the next round tries again."""
        try:
            await work
        except Exception as exc:
            log.error("dispatching failed id=%s error=%s", item_id, type(exc).__name__)

    async def _dispatch_case(self, case_id: uuid.UUID) -> None:
        intake = await self.cases.task_of(case_id) == "invoice"
        process, workflow_id = (
            (INTAKE, intake_id(case_id)) if intake else (PROPOSE, propose_id(case_id))
        )
        state = await self._engine.state(workflow_id)
        if state is None:
            await self._engine.start(process, workflow_id, str(case_id))
        elif state != "running":
            # It ended without a result, for example because it failed too often.
            await self.cases.hand_over(case_id, f"workflow_{state}")

    async def _dispatch_approval(self, seen: UnsettledApproval) -> None:
        if seen.status != "approved" or seen.final_outcome is not None:
            await self.cases.settle(seen)
            return
        # If this workflow is stuck, the deadlines of the approval end the waiting.
        workflow_id = execute_id(seen.id)
        if not seen.has_execution and await self._engine.state(workflow_id) is None:
            await self._engine.start(EXECUTE, workflow_id, str(seen.id))
