"""Retention, export and erasure. It calls the other modules only through their interfaces.

Export, rules and new erasure jobs also work from the command line. Only the API deletes, because
it runs the workflow engine whose data must be deleted too.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any, Final, Literal, Protocol, cast

from sqlalchemy import Date, func, select
from sqlalchemy.dialects.postgresql import insert

from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService
from app.core.db import Database
from app.privacy.models import ErasureJob, RetentionRule, RetentionRun
from app.workflows.interface import CaseDeletionBlockedError, CaseRecords

log = logging.getLogger("app.privacy")

CASES: Final = "cases"
JobStatus = Literal["open", "deleting_account", "done"]

# Codes of an open job: why it has to wait.
BLOCKED_BY_EXECUTION: Final = "blocked_by_execution"
ACCOUNT_NOT_ACTIVE: Final = "account_not_active"


class DeleteCase(Protocol):
    """Deletes a case with approvals and workflow data, or raises CaseDeletionBlockedError."""

    async def __call__(self, case_id: uuid.UUID, code: str) -> None: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class JobInfo:
    id: uuid.UUID
    status: JobStatus
    code: str | None


def _job_info(row: ErasureJob) -> JobInfo:
    return JobInfo(id=row.id, status=cast("JobStatus", row.status), code=row.code)


class PrivacyService:
    def __init__(
        self,
        db: Database,
        auth: AuthService,
        audit: AuditService,
        approvals: ApprovalService,
    ) -> None:
        self._db = db
        self._auth = auth
        self._audit = audit
        self._approvals = approvals
        self._records = CaseRecords(db)

    # ----- retention rules ------------------------------------------------------------

    async def get_retention_days(self) -> int | None:
        async with self._db.transaction() as s:
            return (await s.get_one(RetentionRule, CASES)).days

    async def set_retention_days(self, days: int | None) -> None:
        """None turns off the automatic deletion of closed cases."""
        async with self._db.transaction() as s:
            (await s.get_one(RetentionRule, CASES)).days = days

    # ----- export ---------------------------------------------------------------------

    async def _find_user(self, email: str) -> tuple[uuid.UUID, dict[str, object]] | None:
        exported = await self._auth.export_person(email)
        if exported is None:
            return None
        user = cast("dict[str, str]", exported["user"])
        return uuid.UUID(user["id"]), exported

    async def export_person(self, email: str) -> dict[str, object] | None:
        """All data about a person, from all modules.

        Own cases are complete. Cases of other people only show what this person did there.
        """
        found = await self._find_user(email)
        if found is None:
            return None
        user_id, account = found
        cases = await self._records.list_by_user(user_id)
        approvals = await self._approvals.export_for_cases([case.id for case in cases])
        async with self._db.transaction() as s:
            job = await s.scalar(select(ErasureJob).where(ErasureJob.user_id == user_id))
        return {
            "account": account,
            "cases": [asdict(case) for case in cases],
            "approvals": [asdict(approval) for approval in approvals],
            "decisions_for_others": await self._approvals.export_decisions(user_id),
            "events": [asdict(e) for e in await self._audit.list_events_by_user(user_id)],
            "erasure_job": asdict(_job_info(job)) if job is not None else None,
        }

    # ----- erasure jobs ---------------------------------------------------------------

    async def request_erasure(self, email: str) -> JobInfo | None:
        """Create the job for a person, or return the existing one. None: unknown user."""
        found = await self._find_user(email)
        if found is None:
            return None
        user_id, _ = found
        async with self._db.transaction() as s:
            await s.execute(
                insert(ErasureJob)
                .values(id=uuid.uuid4(), user_id=user_id, status="open")
                .on_conflict_do_nothing(index_elements=[ErasureJob.user_id])
            )
            job = await s.scalar(select(ErasureJob).where(ErasureJob.user_id == user_id))
            return _job_info(job) if job is not None else None

    async def get_job(self, job_id: uuid.UUID) -> JobInfo | None:
        async with self._db.transaction() as s:
            row = await s.get(ErasureJob, job_id)
            return _job_info(row) if row is not None else None

    # ----- deletion (API only) --------------------------------------------------------

    async def process_erasures(self, delete_case: DeleteCase) -> None:
        async with self._db.transaction() as s:
            jobs = list(
                await s.scalars(
                    select(ErasureJob)
                    .where(ErasureJob.status != "done")
                    .order_by(ErasureJob.requested_at)
                )
            )
        for job in jobs:
            if job.user_id is None:
                continue
            try:
                await self._erase(job.id, job.user_id, job.status, delete_case)
            except Exception as exc:  # the next round tries again; other jobs continue
                log.error("erasure failed job_id=%s error=%s", job.id, type(exc).__name__)

    async def _update_job(
        self, job_id: uuid.UUID, status: JobStatus, code: str | None = None
    ) -> None:
        async with self._db.transaction() as s:
            # First the time: a query would flush a half-changed row, which the checks reject.
            now: datetime = (await s.execute(select(func.clock_timestamp()))).scalar_one()
            row = await s.get_one(ErasureJob, job_id, with_for_update=True)
            row.status = status
            row.code = code
            if status == "done":
                row.user_id = None
                row.finished_at = now

    async def _delete_cases(self, user_id: uuid.UUID, delete_case: DeleteCase) -> bool:
        """Delete all cases of a person. If one of them is blocked, nothing is deleted."""
        case_ids = await self._records.list_ids_by_user(user_id)
        if await self._approvals.blocks_deletion(case_ids):
            return False
        try:
            for case_id in case_ids:
                await delete_case(case_id, "person")
        except CaseDeletionBlockedError:
            # An execution has started in the meantime; the rest follows later.
            return False
        return True

    async def _erase(
        self, job_id: uuid.UUID, user_id: uuid.UUID, status: str, delete_case: DeleteCase
    ) -> None:
        if not await self._delete_cases(user_id, delete_case):
            await self._update_job(job_id, "open", BLOCKED_BY_EXECUTION)
            return
        user = await self._auth.get_user_info(user_id)
        if user is not None:
            await self._update_job(job_id, "deleting_account")
            await self._auth.delete_person(user.email)
        elif status != "deleting_account":
            # get_user_info also hides inactive accounts, so the account may still exist.
            await self._update_job(job_id, "open", ACCOUNT_NOT_ACTIVE)
            return
        # Until its deletion, the account could create new cases. Now it no longer can.
        if await self._delete_cases(user_id, delete_case):
            await self._update_job(job_id, "done")
        else:
            await self._update_job(job_id, "deleting_account", BLOCKED_BY_EXECUTION)

    async def run_retention_if_due(self, delete_case: DeleteCase) -> bool:
        """Once per day (UTC). A missed or interrupted run is made up for."""
        async with self._db.transaction() as s:
            today = func.timezone("UTC", func.clock_timestamp()).cast(Date)
            run_date = (await s.execute(select(today))).scalar_one()
            await s.execute(insert(RetentionRun).values(run_date=run_date).on_conflict_do_nothing())
            if (await s.get_one(RetentionRun, run_date)).finished_at is not None:
                return False
            days = (await s.get_one(RetentionRule, CASES)).days

        sessions = await self._auth.purge_expired_sessions()
        deleted = blocked = 0
        if days is not None:
            for case_id in await self._records.list_closed(timedelta(days=days)):
                try:
                    await delete_case(case_id, "retention")
                    deleted += 1
                except CaseDeletionBlockedError:
                    blocked += 1
        async with self._db.transaction() as s:
            now: datetime = (await s.execute(select(func.clock_timestamp()))).scalar_one()
            run = await s.get_one(RetentionRun, run_date, with_for_update=True)
            run.deleted_cases += deleted
            run.blocked_cases = blocked
            run.deleted_sessions += sessions
            run.finished_at = now
        return True


class PrivacyRuntime:
    """Runs erasure jobs and the daily deletion in the API process."""

    def __init__(
        self, service: PrivacyService, delete_case: DeleteCase, interval_seconds: float
    ) -> None:
        self._service = service
        self._delete_case = delete_case
        self._interval_seconds = interval_seconds
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run_forever())

    async def stop(self) -> None:
        """Everything that was interrupted continues after the next start."""
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run_forever(self) -> None:
        parts: tuple[Callable[[DeleteCase], Coroutine[Any, Any, object]], ...] = (
            self._service.process_erasures,
            self._service.run_retention_if_due,
        )
        while True:
            for part in parts:
                try:
                    await part(self._delete_case)
                except Exception as exc:  # try again later
                    log.error("privacy run failed error=%s", type(exc).__name__)
            await asyncio.sleep(self._interval_seconds)
