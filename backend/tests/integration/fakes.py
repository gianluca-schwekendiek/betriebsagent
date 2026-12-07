"""Replacements for the workflow engine, the model and the write pipeline."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, cast

from app.agent.interface import (
    AgentAccess,
    AgentResult,
    AgentStep,
    AgentTask,
    ChatTurn,
    ExtractionResult,
    ProposedAction,
    RecordStep,
)
from app.connectors.interface import SourceSystem, Ticket, TicketDraft, TicketUpdate
from app.core.settings import Settings
from app.workflows.interface import ProcessDefinition, Step, WorkflowState

PROPOSAL_ARGS: dict[str, Any] = {
    "subject": "Drucker defekt",
    "description": "Der Drucker druckt nicht.",
    "category": "technical",
    "urgency": "high",
    "contact_id": None,
}
PROPOSAL = AgentResult(
    outcome="proposal",
    code="ok",
    model="fake",
    proposal=ProposedAction(
        action="create_ticket", args=PROPOSAL_ARGS, reason="unchecked model text"
    ),
)


class FakeEngine:
    """Runs processes on the event loop and stores nothing. `forced` overrides a state."""

    def __init__(self) -> None:
        self.processes: dict[str, ProcessDefinition] = {}
        self.tasks: dict[str, asyncio.Task[str]] = {}
        self.forced: dict[str, WorkflowState] = {}
        self.is_running = False
        self.deleted: list[str] = []
        self.failing_deletes = 0

    async def launch(self, processes: Sequence[ProcessDefinition]) -> None:
        self.processes = {process.name: process for process in processes}
        self.is_running = True

    async def _run_step(self, _name: str, step: Step) -> str:
        return await step()

    async def start(self, process: str, workflow_id: str, argument: str) -> None:
        if workflow_id not in self.tasks and workflow_id not in self.forced:
            run = self.processes[process].run(self._run_step, argument)
            self.tasks[workflow_id] = asyncio.ensure_future(run)

    async def state(self, workflow_id: str) -> WorkflowState | None:
        if workflow_id in self.forced:
            return self.forced[workflow_id]
        task = self.tasks.get(workflow_id)
        if task is None:
            return None
        if not task.done():
            return "running"
        return "failed" if task.cancelled() or task.exception() else "finished"

    async def delete(self, workflow_id: str) -> None:
        if self.failing_deletes > 0:
            self.failing_deletes -= 1
            msg = "engine database not reachable"
            raise OSError(msg)
        task = self.tasks.pop(workflow_id, None)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.deleted.append(workflow_id)

    async def finish(self) -> None:
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)

    async def shutdown(self) -> None:
        for task in self.tasks.values():
            task.cancel()
        await self.finish()
        self.is_running = False


class FakeModel:
    """Returns a fixed result and reports one model call per run."""

    def __init__(self, result: AgentResult | Exception = PROPOSAL) -> None:
        self.result = result
        self.requests: list[str] = []
        self.tasks: list[str] = []
        self.accesses: list[AgentAccess] = []
        self.histories: list[tuple[ChatTurn, ...]] = []
        # The model a person chose for each run; None: the task's model.
        self.models: list[str | None] = []

    async def run(
        self,
        task: AgentTask,
        request: str,
        record: RecordStep,
        access: AgentAccess,
        history: Sequence[ChatTurn] = (),
        *,
        model: str | None = None,
    ) -> AgentResult:
        self.requests.append(request)
        self.tasks.append(task)
        self.accesses.append(access)
        self.histories.append(tuple(history))
        self.models.append(model)
        await record(AgentStep(kind="model", model="fake", code="ok", duration_ms=1))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    async def extract_invoice(self, text: str, record: RecordStep) -> ExtractionResult:
        """Not used by these tests; the invoice workflow has its own fake."""
        self.requests.append(text)
        await record(AgentStep(kind="model", model="fake", code="ok", duration_ms=1))
        return ExtractionResult(outcome="needs_human", code="not_configured", model="fake")


def _ticket(system: str, external_id: str, subject: str = "Ticket") -> Ticket:
    return Ticket(
        source_system=cast("SourceSystem", system),
        external_id=external_id,
        synced_at=datetime.now(UTC),
        subject=subject,
        description="",
        category="general",
        urgency="normal",
        status="open",
        contact_id=None,
        assignee=None,
        comments=(),
    )


class FakeWriter:
    """Counts the writes; `before` runs inside the call and may raise.

    `writes` holds created tickets, `changes` comments and updates of existing ones.
    """

    def __init__(self) -> None:
        self.ready = True
        self.ready_checks = 0
        self.writes: list[tuple[str, TicketDraft]] = []
        self.changes: list[tuple[str, str, str | TicketUpdate]] = []
        self.before: Callable[[], Awaitable[None]] | None = None

    async def comment_ticket(self, system: str, external_id: str, text: str) -> Ticket:
        self.changes.append((system, external_id, text))
        if self.before is not None:
            await self.before()
        return _ticket(system, external_id)

    async def update_ticket(self, system: str, external_id: str, change: TicketUpdate) -> Ticket:
        self.changes.append((system, external_id, change))
        if self.before is not None:
            await self.before()
        return _ticket(system, external_id)

    @asynccontextmanager
    async def open(self, _settings: Settings) -> AsyncIterator[Any]:
        yield self

    async def is_ready(self, _system: str) -> bool:
        self.ready_checks += 1
        return self.ready

    async def create_ticket(self, system: str, draft: TicketDraft) -> Ticket:
        self.writes.append((system, draft))
        if self.before is not None:
            await self.before()
        return Ticket(
            source_system="mock-tickets",
            external_id=f"T-{len(self.writes)}",
            synced_at=datetime.now(UTC),
            subject=draft.subject,
            description=draft.description,
            category=draft.category,
            urgency=draft.urgency,
            status="open",
            contact_id=draft.contact_id,
            assignee=None,
            comments=(),
        )
