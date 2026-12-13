"""Retention, export and erasure. It calls the other modules only through their interfaces.

Export, rules and new erasure jobs also work from the command line. Only the API deletes, because
it runs the workflow engine whose data must be deleted too.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final, Literal, Protocol, cast

from sqlalchemy import Date, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService
from app.channels.interface import ConversationRecords
from app.config.interface import (
    ARTICLE_RETENTION_KEY,
    MAIL_RETENTION_KEY,
    RETENTION_KEY,
    SETTINGS_RETENTION_KEY,
    AssigneeErasure,
    ConfigService,
)
from app.contacts.interface import ContactService
from app.core.db import Database
from app.core.settings import Settings
from app.dashboard.interface import DashboardService
from app.knowledge.interface import article_changes_by, delete_expired_articles
from app.privacy.models import ErasureJob, RetentionRule, RetentionRun
from app.workflows.interface import CaseDeletionBlockedError, CaseRecords, ConnectionRecords

log = logging.getLogger("app.privacy")

CASES: Final = "cases"
# Decision 0049: articles with their versions, and the history of the settings.
ARTICLES: Final = "articles"
SETTINGS_HISTORY: Final = "settings_history"
# Decision 0060: closed cases of the task `mail`, with a period of their own.
MAILS: Final = "mails"
MAIL_TASK: Final = "mail"
RetentionType = Literal["cases", "articles", "settings_history", "mails"]
RETENTION_TYPES: Final[tuple[RetentionType, ...]] = (CASES, ARTICLES, SETTINGS_HISTORY, MAILS)
# Where a change of each period goes in the history of the settings (decisions 0046, 0049).
_HISTORY_KEY: Final[dict[RetentionType, str]] = {
    CASES: RETENTION_KEY,
    ARTICLES: ARTICLE_RETENTION_KEY,
    SETTINGS_HISTORY: SETTINGS_RETENTION_KEY,
    MAILS: MAIL_RETENTION_KEY,
}
JobStatus = Literal["open", "deleting_account", "done"]

# Codes of an open job: why it has to wait.
BLOCKED_BY_EXECUTION: Final = "blocked_by_execution"
ACCOUNT_NOT_ACTIVE: Final = "account_not_active"

# Fields with user IDs. The export does not contain the IDs of other people.
_USER_FIELDS: Final = frozenset({"actor_user_id", "decided_by", "requested_by", "resolved_by"})


class AccountNotAvailableError(Exception):
    """The account was deleted or is no longer active."""


def _without_others(value: object, user_id: uuid.UUID) -> object:
    if isinstance(value, dict):
        return {
            key: None if key in _USER_FIELDS and item != user_id else _without_others(item, user_id)
            for key, item in value.items()
        }
    return value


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


def _days_text(days: int | None) -> str:
    """The period as the settings page shows it: empty for no automatic deletion."""
    return "" if days is None else str(days)


class MailIndex(Protocol):
    """The mails of a sender in the knowledge index (decision 0060)."""

    async def export(self, address: str) -> list[dict[str, str]]: ...

    async def forget(self, address: str) -> None:
        """The sender's mails leave the index and never come back."""
        ...


class PrivacyService:
    def __init__(
        self,
        db: Database,
        auth: AuthService,
        audit: AuditService,
        approvals: ApprovalService,
        mail_index: MailIndex | None = None,
    ) -> None:
        """Without `mail_index`, export and erasure leave the mails in the index alone."""
        self._db = db
        self._mail_index = mail_index
        self._auth = auth
        self._audit = audit
        self._approvals = approvals
        self._records = CaseRecords(db)
        self._conversations = ConversationRecords(db)
        self._config = ConfigService(db)
        self._dashboard = DashboardService(db)
        self._connections = ConnectionRecords(db)
        self._contacts = ContactService(db)
        # Creating a case and deleting the account exclude each other. A lock in this process is
        # enough, because both only happen in the API.
        self._account_lock = asyncio.Lock()

    @asynccontextmanager
    async def keep_account(self, user_id: uuid.UUID) -> AsyncIterator[None]:
        """Within this block, the account exists and is not deleted.

        Otherwise, a request that has already passed the login check could store data after the
        erasure has finished. Raises AccountNotAvailableError.
        """
        async with self._account_lock:
            if await self._auth.get_user_info(user_id) is None:
                raise AccountNotAvailableError
            yield

    # ----- retention rules ------------------------------------------------------------

    async def get_retention_days(self, data_type: RetentionType = CASES) -> int | None:
        async with self._db.transaction() as s:
            return (await s.get_one(RetentionRule, data_type)).days

    async def set_retention_days(
        self,
        days: int | None,
        *,
        data_type: RetentionType = CASES,
        changed_by: uuid.UUID | None = None,
    ) -> None:
        """None turns off the automatic deletion of this type of data; without a type, of
        closed cases (decision 0049 added articles and the history of the settings).

        A change goes into the history of the settings (decision 0046): `changed_by` is the admin
        on the settings page, None the command line.
        """
        async with self._db.transaction() as s:
            rule = await s.get_one(RetentionRule, data_type, with_for_update=True)
            old = rule.days
            rule.days = days
        if old == days:
            return
        try:
            await self._config.record(
                _HISTORY_KEY[data_type],
                _days_text(old),
                _days_text(days),
                changed_by=changed_by,
            )
        except SQLAlchemyError:
            # The period is set already; only its entry in the history is missing.
            log.error("retention period changed without an entry in the history")

    # ----- export ---------------------------------------------------------------------

    async def _find_user(self, email: str) -> tuple[uuid.UUID, dict[str, object]] | None:
        exported = await self._auth.export_person(email)
        if exported is None:
            return None
        user = cast("dict[str, str]", exported["user"])
        return uuid.UUID(user["id"]), exported

    async def export_assignee(self, name: str, settings: Settings) -> dict[str, object] | None:
        """A person named in TICKET_ASSIGNEES (`Name=ID`), who need not have an account:
        the current value and the history of the settings (decision 0049)."""
        return await self._config.export_assignee(name, settings)

    async def erase_assignee(self, name: str, settings: Settings) -> AssigneeErasure:
        """Removes such a person from the current value and from the history. Approvals that
        assigned a ticket to the person stay as the record of a decision (decision 0049)."""
        return await self._config.erase_assignee(name, settings)

    async def export_person(self, email: str) -> dict[str, object] | None:
        """All data about a person, from all modules.

        Own cases are complete. Cases of other people only show what this person did there.
        """
        found = await self._find_user(email)
        mailbox = await self._export_mail_sender(email)
        if found is None:
            # Decision 0060: a sender of mails need not have an account.
            return None if mailbox is None else {"mailbox": mailbox}
        exported = await self._export_account(*found)
        return exported if mailbox is None else exported | {"mailbox": mailbox}

    async def _export_mail_sender(self, address: str) -> dict[str, object] | None:
        """Cases of the agent's mailbox with mail from this address, their approvals, the
        sender's mails in the index and the contact entry of the address; None if there are none
        (decisions 0060, 0063)."""
        case_ids = await self._records.list_ids_by_mail_sender(address)
        mails = await self._mail_index.export(address) if self._mail_index is not None else []
        contact = await self._contacts.export_person(address)
        if not case_ids and not mails and contact is None:
            return None
        cases = await self._records.get_many(case_ids)
        approvals = await self._approvals.export_for_cases(case_ids)
        return {
            "cases": [asdict(cases[case_id]) for case_id in case_ids if case_id in cases],
            "invoices": await self._records.invoices_of(case_ids),
            "approvals": [asdict(approval) for approval in approvals],
            "knowledge_mails": mails,
            "contact": contact,
        }

    async def _export_account(
        self, user_id: uuid.UUID, account: dict[str, object]
    ) -> dict[str, object]:
        cases = await self._records.list_by_user(user_id)
        case_ids = [case.id for case in cases]
        approvals = await self._approvals.export_for_cases(case_ids)
        events = await self._audit.list_events_of_person(user_id, case_ids)
        async with self._db.transaction() as s:
            job = await s.scalar(select(ErasureJob).where(ErasureJob.user_id == user_id))
        return {
            "account": account,
            "cases": [asdict(case) for case in cases],
            "invoices": await self._records.invoices_of(case_ids),
            "conversations": await self._conversations.export_by_owner(user_id),
            "slack_link": await self._conversations.export_slack_link(user_id),
            "approvals": [_without_others(asdict(a), user_id) for a in approvals],
            "decisions_for_others": await self._approvals.export_decisions(user_id),
            # Kept after the erasure, like decisions (decision 0046).
            "settings_changes": await self._config.export_by_actor(user_id),
            # Kept after the erasure as well (decision 0047).
            "knowledge_article_changes": await article_changes_by(self._db, user_id),
            "start_page": await self._dashboard.export_person(user_id),
            # Kept after the erasure, like settings changes (decision 0063).
            "contact_changes": await self._contacts.export_by_actor(user_id),
            # Kept after the erasure, like settings changes (decision 0053).
            "pipeline_connections": await self._connections.export_by_actor(user_id),
            "events": [_without_others(asdict(event), user_id) for event in events],
            "erasure_job": asdict(_job_info(job)) if job is not None else None,
        }

    async def export_caller(self, caller_hmac: str) -> dict[str, object] | None:
        """All data about a caller, found by the HMAC of the number (decision 0038).

        Every call has its own pseudonym; None: no call with consent from this number.
        """
        owners = await self._conversations.owners_of_caller(caller_hmac)
        if not owners:
            return None
        calls: list[dict[str, object]] = []
        for owner in owners:
            cases = await self._records.list_by_user(owner)
            case_ids = [case.id for case in cases]
            approvals = await self._approvals.export_for_cases(case_ids)
            events = await self._audit.list_events_of_person(owner, case_ids)
            calls.append(
                {
                    "call": await self._conversations.export_call(owner),
                    "cases": [asdict(case) for case in cases],
                    "conversations": await self._conversations.export_by_owner(owner),
                    "approvals": [_without_others(asdict(a), owner) for a in approvals],
                    "events": [_without_others(asdict(event), owner) for event in events],
                }
            )
        return {"calls": calls}

    # ----- erasure jobs ---------------------------------------------------------------

    async def request_caller_erasure(self, caller_hmac: str) -> list[JobInfo]:
        """One job per call of this number; empty: no call with consent from it.

        The pseudonym of a call has no account, so its job ends once cases, conversations and the
        call are deleted.
        """
        owners = await self._conversations.owners_of_caller(caller_hmac)
        return [await self._request_erasure_of(owner) for owner in owners]

    async def _request_erasure_of(self, user_id: uuid.UUID) -> JobInfo:
        async with self._db.transaction() as s:
            await s.execute(
                insert(ErasureJob)
                .values(id=uuid.uuid4(), user_id=user_id, status="open")
                .on_conflict_do_nothing(index_elements=[ErasureJob.user_id])
            )
            job = await s.scalar(select(ErasureJob).where(ErasureJob.user_id == user_id))
            if job is None:  # cannot happen: the row was just inserted or already there
                msg = "erasure job missing"
                raise RuntimeError(msg)
            return _job_info(job)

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

    async def request_mail_erasure(self, address: str) -> JobInfo | None:
        """The job for a sender of mails, or the existing one; None: no case of the mailbox and
        no mail in the index from this address (decision 0060). The job holds the address
        until it is done."""
        if await self._export_mail_sender(address) is None:
            return None
        sender = address.strip().lower()[:254]
        async with self._db.transaction() as s:
            await s.execute(
                insert(ErasureJob)
                .values(id=uuid.uuid4(), mail_sender=sender, status="open")
                .on_conflict_do_nothing(index_elements=[ErasureJob.mail_sender])
            )
            job = await s.scalar(select(ErasureJob).where(ErasureJob.mail_sender == sender))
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
            try:
                if job.mail_sender is not None:
                    await self._erase_mail_sender(job.id, job.mail_sender, delete_case)
                    continue
                if job.user_id is None:
                    continue
                await self._erase(job.id, job.user_id, delete_case)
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
                row.mail_sender = None
                row.finished_at = now

    async def _delete_cases(self, user_id: uuid.UUID, delete_case: DeleteCase) -> bool:
        """Delete all cases and conversations of a person. If a case is blocked, nothing is
        deleted."""
        case_ids = await self._records.list_ids_by_user(user_id)
        if not await self._approvals.blocks_deletion(case_ids):
            try:
                for case_id in case_ids:
                    await delete_case(case_id, "person")
            except CaseDeletionBlockedError:
                pass  # an execution has started in the meantime; the rest follows later
            else:
                await self._conversations.delete_by_owner(user_id)
                return True
        # Until then, nothing else of this person may be approved or executed.
        await self._approvals.withdraw_open(case_ids)
        return False

    async def _erase_mail_sender(
        self, job_id: uuid.UUID, address: str, delete_case: DeleteCase
    ) -> None:
        """The cases of the mailbox with mail from this address, then the sender's mails in the
        index (decision 0060). The mails in the mailbox itself stay: the app does not write
        there without an approval."""
        case_ids = await self._records.list_ids_by_mail_sender(address)
        if not await self._approvals.blocks_deletion(case_ids):
            try:
                for case_id in case_ids:
                    await delete_case(case_id, "person")
            except CaseDeletionBlockedError:
                pass  # an execution has started in the meantime; the rest follows later
            else:
                if self._mail_index is not None:
                    await self._mail_index.forget(address)
                # The entry of exactly this address and its history (decision 0063).
                await self._contacts.erase_person(address)
                await self._update_job(job_id, "done")
                return
        await self._approvals.withdraw_open(case_ids)
        await self._update_job(job_id, "open", BLOCKED_BY_EXECUTION)

    async def _erase(self, job_id: uuid.UUID, user_id: uuid.UUID, delete_case: DeleteCase) -> None:
        if not await self._delete_cases(user_id, delete_case):
            await self._update_job(job_id, "open", BLOCKED_BY_EXECUTION)
            return
        # The own start page (decision 0051).
        await self._dashboard.delete_person(user_id)
        user = await self._auth.get_user_info(user_id)
        if user is not None:
            await self._update_job(job_id, "deleting_account")
            async with self._account_lock:
                await self._auth.delete_person(user.email)
        elif await self._auth.get_display_name(user_id) is not None:
            await self._update_job(job_id, "open", ACCOUNT_NOT_ACTIVE)
            return
        # Until now, the account could create new cases (see keep_account).
        if await self._delete_cases(user_id, delete_case):
            await self._update_job(job_id, "done")
        else:
            await self._update_job(job_id, "open", BLOCKED_BY_EXECUTION)

    async def _count(
        self,
        run_date: date,
        *,
        cases: int = 0,
        sessions: int = 0,
        article_versions: int = 0,
        setting_changes: int = 0,
    ) -> None:
        """Count immediately, so an interrupted run loses at most the last deletion."""
        async with self._db.transaction() as s:
            run = await s.get_one(RetentionRun, run_date, with_for_update=True)
            run.deleted_cases += cases
            run.deleted_sessions += sessions
            run.deleted_article_versions += article_versions
            run.deleted_setting_changes += setting_changes

    async def _delete_expired_history(self, run_date: date) -> None:
        """Articles and the history of the settings, each by its own period (decision 0049).

        One statement each, inside a function of the schema owner; a changed period applies
        from the next run."""
        articles = await self.get_retention_days(ARTICLES)
        if articles is not None:
            deleted = await delete_expired_articles(self._db, articles)
            await self._count(run_date, article_versions=deleted)
        settings = await self.get_retention_days(SETTINGS_HISTORY)
        if settings is not None:
            deleted = await self._config.delete_expired_changes(settings)
            await self._count(run_date, setting_changes=deleted)

    async def _delete_expired_mail_cases(self, run_date: date, delete_case: DeleteCase) -> int:
        """Closed cases of the task `mail` by their own period (decision 0060); the number that
        an execution blocks."""
        days = await self.get_retention_days(MAILS)
        if days is None:
            return 0
        blocked = 0
        for case_id in await self._records.list_closed(timedelta(days=days), task=MAIL_TASK):
            try:
                await delete_case(case_id, "retention")
            except CaseDeletionBlockedError:
                blocked += 1
            else:
                await self._count(run_date, cases=1)
        return blocked

    async def run_retention_if_due(self, delete_case: DeleteCase) -> bool:
        """Once per day (UTC). A missed or interrupted run is made up for.

        If the period changes during the run, the next round starts again with the new one. Only
        a deletion that has already started still follows the old period.
        """
        async with self._db.transaction() as s:
            today = func.timezone("UTC", func.clock_timestamp()).cast(Date)
            run_date = (await s.execute(select(today))).scalar_one()
            await s.execute(insert(RetentionRun).values(run_date=run_date).on_conflict_do_nothing())
            if (await s.get_one(RetentionRun, run_date)).finished_at is not None:
                return False
            days = (await s.get_one(RetentionRule, CASES)).days

        await self._count(run_date, sessions=await self._auth.purge_expired_sessions())
        blocked = 0
        if days is not None:
            for case_id in await self._records.list_closed(timedelta(days=days)):
                if await self.get_retention_days() != days:
                    return False
                try:
                    await delete_case(case_id, "retention")
                except CaseDeletionBlockedError:
                    blocked += 1
                else:
                    await self._count(run_date, cases=1)
            # Conversations follow the same period, counted from their last message.
            await self._conversations.delete_inactive(timedelta(days=days))
        blocked += await self._delete_expired_mail_cases(run_date, delete_case)
        await self._delete_expired_history(run_date)
        async with self._db.transaction() as s:
            now: datetime = (await s.execute(select(func.clock_timestamp()))).scalar_one()
            run = await s.get_one(RetentionRun, run_date, with_for_update=True)
            run.blocked_cases = blocked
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
