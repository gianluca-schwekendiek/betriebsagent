"""One runtime with a replaced engine, model and write pipeline, shared by several tests."""

import uuid
from typing import Any

from sqlalchemy import text

from app.approvals.interface import (
    ApprovalInfo,
    ApprovalService,
    Decider,
    Decision,
    DecisionKind,
)
from app.audit.interface import AuditService
from app.core.db import Database
from app.core.settings import Settings
from app.workflows.execution import ActionExecutor
from app.workflows.interface import CaseInfo, WorkflowRuntime
from tests.integration.fakes import FakeEngine, FakeModel, FakeWriter
from tests.integration.helpers import wait_until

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
