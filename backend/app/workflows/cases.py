"""Cases: a request, the agent run for it and the state that follows from its approval."""

import logging
import uuid
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Literal, cast

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.interface import (
    AgentAccess,
    AgentResult,
    AgentStep,
    AgentTask,
    ChatTurn,
    ModelClient,
    ProposedAction,
)
from app.approvals.interface import (
    ACTION_RULES,
    SEND_MAIL,
    ApprovalService,
    DeletionBlockedError,
    InvalidActionError,
    NewApproval,
    UnsettledApproval,
    approval_id_for,
)
from app.audit.interface import Actor, NewEvent, append_event, event_id
from app.core.db import Database, day_start
from app.workflows.mail_addresses import addressed
from app.workflows.models import Case, Invoice, MailCase

log = logging.getLogger("app.workflows")

CaseStatus = Literal["new", "waiting", "unclear", "completed", "needs_human"]
# Test requests from the form; chat messages are ticket triage (`triage`).
CASE_TASK: Final[AgentTask] = "support"
# Questions of callers (decision 0038). Callers are external whatever their pseudonym is.
PHONE_TASK: Final[AgentTask] = "phone"
_PHONE_ORIGIN: Final = "Eingang: Telefon · Vorgang {case_id}"
_ASSIGN_TICKET: Final = "assign_ticket"
# Instead of a model: a person wrote the proposal (decision 0060).
_BY_PERSON: Final = "person"


MAX_REQUEST_LENGTH: Final = 10_000
_MAX_ANSWER_LENGTH: Final = 20_000
_MAX_REASON_LENGTH: Final = 2_000
# As long as approvals allows the description of a ticket.
_MAX_DESCRIPTION_LENGTH: Final = 20_000
_RUN_NO: Final = 1
# Only in the database: such cases have no content and are never shown.
_DELETING: Final = "deleting"
_LIST_LIMIT: Final = 200
_CLOSED: Final = frozenset({"completed", "needs_human"})
_EVENT_KINDS: Final[dict[str, str]] = {
    "waiting": "case.waiting",
    "unclear": "case.unclear",
    "completed": "case.completed",
    "needs_human": "case.handed_over",
}


class CaseNotFoundError(Exception):
    """The case does not exist or belongs to an area of other users."""


class CaseConflictError(Exception):
    """The same request ID was already used for another text or a deleted case."""


class CaseDeletionBlockedError(Exception):
    """An execution is running, or its outcome is unknown and not resolved."""


class DailyLimitReachedError(Exception):
    """A daily limit of decision 0064 is reached: `person` (cases with a model) or `uploads`
    (uploaded invoices). Nothing was stored."""

    def __init__(self, kind: Literal["person", "uploads"]) -> None:
        super().__init__(kind)
        self.kind = kind


async def lock_person(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Counting and storing for one person happen one after the other, until the transaction
    ends."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"daily-limit:{user_id}"},
    )


class InvalidRequestTextError(Exception):
    """The text is empty, too long or contains characters that cannot be stored."""


# Reads the current rights of a person; None if the account is gone or inactive.
AccessOf = Callable[[uuid.UUID], Awaitable[AgentAccess | None]]
# The rights for an answer to a mail of this sender, by its contact level (decision 0063): the
# address and whether the mailbox's sender check passed. None: the sender is blocked.
MailAccessOf = Callable[[str, bool], Awaitable[AgentAccess | None]]
# Stores what belongs to a new case, in the transaction that creates it.
OnCreated = Callable[[AsyncSession, uuid.UUID], Awaitable[None]]
# Follow-up work of a process when a case is brought in line with its approval (same transaction).
AfterSettle = Callable[[AsyncSession, Case, UnsettledApproval], Awaitable[None]]


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseSource:
    """A knowledge source an answer cites, with its label in the answer (Q1, Q2, ...)."""

    label: str
    source: str
    external_id: str
    title: str
    heading: str


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseCount:
    """How many cases of one task have one status (overview of the dashboard)."""

    task: str
    status: CaseStatus
    count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseInfo:
    id: uuid.UUID
    area: str
    status: CaseStatus
    code: str | None
    requested_by: uuid.UUID
    request_text: str
    answer_text: str | None
    model: str | None
    created_at: datetime
    closed_at: datetime | None
    answer_sources: tuple[CaseSource, ...] = ()
    task: str = CASE_TASK
    # Earlier messages of the conversation that the agent saw, oldest first.
    history: tuple[ChatTurn, ...] = ()


def _info(row: Case) -> CaseInfo:
    return CaseInfo(
        id=row.id,
        area=row.area,
        status=cast("CaseStatus", row.status),
        code=row.code,
        requested_by=row.requested_by,
        request_text=row.request_text,
        answer_text=row.answer_text,
        model=row.model,
        created_at=row.created_at,
        closed_at=row.closed_at,
        answer_sources=tuple(CaseSource(**source) for source in row.answer_sources or ()),
        task=row.task,
        history=_turns(row.history),
    )


def _turns(stored: list[dict[str, str]] | None) -> tuple[ChatTurn, ...]:
    return tuple(
        ChatTurn(role="agent" if turn.get("role") == "agent" else "user", text=turn.get("text", ""))
        for turn in stored or ()
    )


def approval_ids(case_id: uuid.UUID) -> list[uuid.UUID]:
    """All approvals the case can have had, also after their deletion."""
    return [approval_id_for(case_id, run_no) for run_no in range(1, _RUN_NO + 1)]


def _storable(text: str, limit: int) -> str:
    """Model text: Postgres cannot store null characters."""
    return text.replace("\x00", "")[:limit]


def _with_origin(description: object, case_id: uuid.UUID) -> object:
    """A ticket from the phone says where it came from; the code adds it, not the model."""
    if not isinstance(description, str):
        return description  # approvals refuses it
    origin = _PHONE_ORIGIN.format(case_id=case_id)
    room = _MAX_DESCRIPTION_LENGTH - len(origin) - 2
    return f"{description[:room].rstrip()}\n\n{origin}"


def _settled_status(seen: UnsettledApproval) -> tuple[CaseStatus, str]:
    if seen.status != "approved":
        return "needs_human", seen.status
    match seen.final_outcome:
        case "executed":
            return "completed", "executed"
        case "not_executed":
            return "needs_human", "not_executed"
        case _:
            return "unclear", "unknown"


class CaseRecords:
    """Read access to cases for export and deletion; needs no model and no engine."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def list_by_user(self, user_id: uuid.UUID) -> list[CaseInfo]:
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Case)
                .where(Case.requested_by == user_id, Case.status != _DELETING)
                .order_by(Case.created_at)
            )
            return [_info(row) for row in rows]

    async def invoices_of(self, case_ids: Collection[uuid.UUID]) -> list[dict[str, object]]:
        """For the export of a person: the invoices they uploaded, with what was read and checked.

        The file itself is not part of it: it is the supplier's document, not data about the person.
        """
        if not case_ids:
            return []
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Invoice).where(Invoice.case_id.in_(case_ids)).order_by(Invoice.created_at)
            )
            return [
                {
                    "case_id": str(row.case_id),
                    "file_name": row.file_name,
                    "media_type": row.media_type,
                    "size": row.size,
                    "sha256": row.sha256,
                    "fields": row.fields,
                    "fields_source": row.fields_source,
                    "issues": row.issues,
                    "proposal": row.proposal,
                }
                for row in rows
            ]

    async def get_many(self, case_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, CaseInfo]:
        """The cases with these IDs, without an area filter: for the channel that asked.

        Missing IDs were never created or are deleted.
        """
        if not case_ids:
            return {}
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Case).where(Case.id.in_(case_ids), Case.status != _DELETING)
            )
            return {row.id: _info(row) for row in rows}

    async def list_ids_by_user(self, user_id: uuid.UUID) -> list[uuid.UUID]:
        """Also cases that are being deleted, so an interrupted deletion can continue."""
        async with self._db.transaction() as s:
            rows = await s.scalars(select(Case.id).where(Case.requested_by == user_id))
            return list(rows)

    async def list_closed(self, older_than: timedelta, task: str | None = None) -> list[uuid.UUID]:
        """Closed cases older than this; with `task`, only those of the task (decision 0060)."""
        query = select(Case.id).where(Case.closed_at <= func.clock_timestamp() - older_than)
        if task is not None:
            query = query.where(Case.task == task)
        async with self._db.transaction() as s:
            return list(await s.scalars(query.order_by(Case.closed_at)))

    async def list_ids_by_mail_sender(self, address: str) -> list[uuid.UUID]:
        """Cases from the agent's mailbox with mail from this address, in any case of letters:
        suggested answers (task `mail`) and invoices (decision 0060)."""
        address = address.strip().lower()
        replies = select(MailCase.case_id).where(func.lower(MailCase.sender) == address)
        invoices = select(Invoice.case_id).where(func.lower(Invoice.mail_sender) == address)
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Case.id)
                .where(Case.id.in_(replies.union(invoices)), Case.status != _DELETING)
                .order_by(Case.created_at)
            )
            return list(rows)


class CaseService:
    def __init__(
        self,
        db: Database,
        approvals: ApprovalService,
        model_client: ModelClient,
        access_of: AccessOf | None = None,
        *,
        mail_access_of: MailAccessOf | None = None,
        per_person_day: int | None = None,
    ) -> None:
        """`per_person_day`: cases with a model a person may start per day (decision 0064)."""
        self._db = db
        self._approvals = approvals
        self._model_client = model_client
        self._access_of = access_of
        self._mail_access_of = mail_access_of
        self._per_person_day = per_person_day
        # Set by the invoice process (milestone 6).
        self.after_settle: AfterSettle | None = None

    async def _within_limit(self, s: AsyncSession, user_id: uuid.UUID) -> None:
        if self._per_person_day is None:
            return
        count = await s.scalar(
            select(func.count())
            .select_from(Case)
            .where(Case.requested_by == user_id, Case.counted, Case.created_at >= day_start())
        )
        if (count or 0) >= self._per_person_day:
            raise DailyLimitReachedError("person")

    async def check_daily_limit(self, user_id: uuid.UUID) -> None:
        """Before a chat message is stored: raises DailyLimitReachedError if the person cannot
        start another case today."""
        async with self._db.transaction() as s:
            await self._within_limit(s, user_id)

    async def _sender_access(self, sender: str, authenticated: bool) -> AgentAccess | None:
        """Without contacts, every sender sees public knowledge only."""
        if self._mail_access_of is None:
            return AgentAccess(external=True, correspondent=sender.strip().lower())
        return await self._mail_access_of(sender, authenticated)

    async def _access(self, user_id: uuid.UUID) -> AgentAccess:
        """Read for every run; without an account, only public knowledge is visible."""
        if self._access_of is None:
            return AgentAccess()
        return await self._access_of(user_id) or AgentAccess()

    # ----- requests -------------------------------------------------------------------

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        request_id: uuid.UUID,
        area: str,
        text: str,
        task: AgentTask = CASE_TASK,
        history: Sequence[ChatTurn] = (),
        on_created: OnCreated | None = None,
        actor: Actor = "user",
        model: str | None = None,
        limited: bool = False,
    ) -> CaseInfo:
        """Create a case. The same request ID of a user never creates a second case.

        `limited`: the case counts for the daily limit of the person (decision 0064); reached,
        DailyLimitReachedError is raised and nothing is stored. A repeated request never counts.

        `history` is a copy of the earlier messages of a conversation; it stays with the case.
        `on_created` stores what belongs to a new case, in the same transaction. `model` is the
        model the person chose (decision 0054); a repeated request keeps the first choice.
        """
        if not text.strip() or len(text) > MAX_REQUEST_LENGTH or "\x00" in text:
            raise InvalidRequestTextError
        stored = [{"role": turn.role, "text": turn.text.replace("\x00", "")} for turn in history]
        case_id = uuid.uuid5(user_id, str(request_id))
        async with self._db.transaction() as s:
            if limited and await s.get(Case, case_id) is None:
                await lock_person(s, user_id)
                await self._within_limit(s, user_id)
            created = await s.scalar(
                insert(Case)
                .values(
                    id=case_id,
                    area=area,
                    status="new",
                    requested_by=user_id,
                    request_text=text,
                    task=task,
                    history=stored or None,
                    requested_model=model,
                    counted=limited,
                )
                .on_conflict_do_nothing(index_elements=[Case.id])
                .returning(Case.id)
            )
            row = await s.get_one(Case, case_id)
            if created is None:
                same = (row.request_text, row.area, row.task) == (text, area, task)
                if row.status == _DELETING or not same:
                    raise CaseConflictError
                return _info(row)
            is_new = await append_event(
                s,
                NewEvent(
                    id=event_id(case_id, "created"),
                    case_id=case_id,
                    area=area,
                    kind="case.created",
                    actor=actor,
                    actor_user_id=user_id if actor == "user" else None,
                ),
            )
            if not is_new:
                # The history of a deleted case remains; a new case must not continue it.
                raise CaseConflictError
            if on_created is not None:
                await on_created(s, case_id)
            return _info(row)

    async def create_proposal(
        self,
        *,
        user_id: uuid.UUID,
        request_id: uuid.UUID,
        area: str,
        text: str,
        task: AgentTask,
        proposal: ProposedAction,
    ) -> CaseInfo:
        """A case with a proposal a person wrote, without a model (decision 0060). It waits for
        the approval at once, so the dispatcher never runs the agent on it. Raises
        InvalidActionError for a proposal the rules refuse; then nothing is stored."""

        async def propose(session: AsyncSession, case_id: uuid.UUID) -> None:
            row = await session.get_one(Case, case_id)
            result = AgentResult(
                outcome="proposal", code="proposal", model=_BY_PERSON, proposal=proposal
            )
            status, code = await self._apply_result(session, row, result)
            if status != "waiting":
                raise InvalidActionError("args")
            # The person is in the event `case.created`; waiting follows from the proposal.
            await self._set_status(session, row, status, code, key="result")

        return await self.create(
            user_id=user_id,
            request_id=request_id,
            area=area,
            text=text,
            task=task,
            on_created=propose,
        )

    async def create_handed_over(
        self,
        *,
        user_id: uuid.UUID,
        request_id: uuid.UUID,
        area: str,
        text: str,
        task: AgentTask,
        code: str,
        on_created: OnCreated | None = None,
    ) -> CaseInfo:
        """A case a person takes over at once, for something the agent cannot work on."""

        async def hand_over(session: AsyncSession, case_id: uuid.UUID) -> None:
            if on_created is not None:
                await on_created(session, case_id)
            row = await session.get_one(Case, case_id)
            await self._set_status(session, row, "needs_human", code, key="result")

        return await self.create(
            user_id=user_id,
            request_id=request_id,
            area=area,
            text=text,
            task=task,
            on_created=hand_over,
            actor="system",
        )

    async def list_cases(self, areas: Collection[str]) -> list[CaseInfo]:
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Case)
                .where(Case.area.in_(areas), Case.status != _DELETING)
                .order_by(Case.created_at.desc())
                .limit(_LIST_LIMIT)
            )
            return [_info(row) for row in rows]

    async def count_cases(self, areas: Collection[str]) -> list[CaseCount]:
        """All cases of the given areas, counted by task and status; no limit, no content."""
        async with self._db.transaction() as s:
            rows = await s.execute(
                select(Case.task, Case.status, func.count())
                .where(Case.area.in_(areas), Case.status != _DELETING)
                .group_by(Case.task, Case.status)
                .order_by(Case.task, Case.status)
            )
            return [
                CaseCount(task=task, status=cast("CaseStatus", status), count=int(count))
                for task, status, count in rows
            ]

    async def tasks_of(self, case_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
        """The task of each case, for the model costs per task (11.12.2026; management only).

        Cases without a row any more, for example erased ones, are missing from the result.
        """
        if not case_ids:
            return {}
        async with self._db.transaction() as s:
            rows = await s.execute(select(Case.id, Case.task).where(Case.id.in_(list(case_ids))))
            return {case_id: str(task) for case_id, task in rows}

    async def get(self, case_id: uuid.UUID, areas: Collection[str]) -> CaseInfo:
        async with self._db.transaction() as s:
            row = await s.scalar(
                select(Case).where(
                    Case.id == case_id, Case.area.in_(areas), Case.status != _DELETING
                )
            )
            if row is None:
                raise CaseNotFoundError
            return _info(row)

    # ----- agent run ------------------------------------------------------------------

    async def run_agent(self, case_id: uuid.UUID) -> str:
        """Run the agent and store its result once. It may run again after a crash.

        The agent never writes to external systems, so repeating the run only costs tokens.
        """
        async with self._db.transaction() as s:
            row = await s.get(Case, case_id)
            if row is None:
                return "deleted"
            if row.status != "new":
                return row.status
            area, text, requested_by = row.area, row.request_text, row.requested_by
            task = cast("AgentTask", row.task)
            history = _turns(row.history)
            chosen = row.requested_model
            # An answer to a received mail: the sender is the reader, not the person (0063).
            answered = await s.get(MailCase, case_id)
            sender = None if answered is None else (answered.sender, answered.authenticated)

        async def record(step: AgentStep) -> None:
            await self._record_step(case_id, area, step)

        try:
            if task == PHONE_TASK:
                # Set by the task, never by the model or an account: public knowledge only.
                access: AgentAccess | None = AgentAccess(external=True)
            elif sender is not None:
                access = await self._sender_access(*sender)
            else:
                access = await self._access(requested_by)
            if access is None:
                # A blocked sender: no model run, a person takes the mail over.
                result = AgentResult(outcome="needs_human", code="contact_blocked", model="unknown")
            else:
                result = await self._model_client.run(
                    task, text, record, access, history, model=chosen
                )
        except Exception as exc:  # whatever happens, a person takes over
            # Only the type: the message could contain content.
            log.error("agent run failed case_id=%s error=%s", case_id, type(exc).__name__)
            result = AgentResult(outcome="needs_human", code="agent_error", model="unknown")
        return await self._save_result(case_id, result)

    async def _record_step(self, case_id: uuid.UUID, area: str, step: AgentStep) -> None:
        """Every attempt is a separate event, so repeated costs stay visible."""
        event = NewEvent(
            id=uuid.uuid4(),
            case_id=case_id,
            area=area,
            kind=f"{step.kind}.called",
            actor="agent",
            code=step.code,
            tool=step.tool,
            model=step.model,
            duration_ms=step.duration_ms,
            input_tokens=step.input_tokens,
            output_tokens=step.output_tokens,
            cost_usd=step.cost_usd,
        )
        async with self._db.transaction() as s:
            await append_event(s, event)

    async def _save_result(self, case_id: uuid.UUID, result: AgentResult) -> str:
        """Proposal, case status and event are stored together, only for a new case."""
        async with self._db.transaction() as s:
            row = await s.get(Case, case_id, with_for_update=True)
            if row is None:
                return "deleted"
            if row.status != "new":
                return row.status
            status, code = await self._apply_result(s, row, result)
            row.model = result.model
            await self._set_status(s, row, status, code, key="result", actor="agent")
            return status

    async def _apply_result(
        self, session: AsyncSession, row: Case, result: AgentResult
    ) -> tuple[CaseStatus, str]:
        if result.outcome == "answer" and result.text is not None:
            row.answer_text = _storable(result.text, _MAX_ANSWER_LENGTH)
            row.answer_sources = [
                {
                    "label": ref.label,
                    "source": ref.source,
                    "external_id": ref.external_id,
                    "title": ref.title,
                    "heading": ref.heading,
                }
                for ref in result.sources
            ]
            return "completed", "answered"
        if result.outcome == "proposal" and result.proposal is not None:
            policy = await self._approvals.current_policy()
            args = dict(result.proposal.args)
            if result.proposal.action == _ASSIGN_TICKET:
                # The model names the person; the id comes only from the configured list.
                args["assignee_id"] = policy.assignees.get(str(args.get("assignee_name")))
            if row.task == PHONE_TASK:
                args["description"] = _with_origin(args.get("description"), row.id)
            action = result.proposal.action
            if action == SEND_MAIL:
                answered = await session.get(MailCase, row.id)
                bound = addressed(args, answered, row.request_text)
                if bound is None:
                    return "needs_human", "invalid_proposal"
                args = bound
            try:
                # From the configuration: the model cannot choose another system.
                system = policy.system_for(action)
            except InvalidActionError:
                return "needs_human", "invalid_proposal"
            # A mail of the agent belongs to the area of its rule, whoever asked (decision 0060).
            area = ACTION_RULES[action].area if action == SEND_MAIL else row.area
            new = NewApproval(
                case_id=row.id,
                run_no=_RUN_NO,
                area=area,
                action=action,
                system=system,
                args=args,
                reason=_storable(result.proposal.reason, _MAX_REASON_LENGTH),
                requested_by=row.requested_by,
            )
            try:
                await self._approvals.create(session, new)
            except InvalidActionError:
                return "needs_human", "invalid_proposal"
            return "waiting", "approval_requested"
        if result.text is not None:
            # Why the agent handed over: unchecked model text for the person who takes over.
            row.answer_text = _storable(result.text, _MAX_REASON_LENGTH)
        return "needs_human", result.code

    async def _set_status(
        self,
        session: AsyncSession,
        row: Case,
        status: CaseStatus,
        code: str,
        *,
        key: str,
        actor: Actor = "system",
    ) -> None:
        # First the time: a query would flush a half-changed row, which the checks reject.
        now: datetime = (await session.execute(select(func.clock_timestamp()))).scalar_one()
        row.status = status
        row.code = code
        row.closed_at = now if status in _CLOSED else None
        event = NewEvent(
            id=event_id(row.id, key),
            case_id=row.id,
            area=row.area,
            kind=_EVENT_KINDS[status],
            actor=actor,
            code=code,
        )
        await append_event(session, event)

    # ----- deletion -------------------------------------------------------------------

    async def start_deletion(self, case_id: uuid.UUID, code: str) -> bool:
        """Erase all content in one transaction. False: there is no such case.

        The empty case remains as a marker until `finish_deletion`, so the deletion of the workflow
        data can continue after a crash.
        """
        async with self._db.transaction() as s:
            row = await s.get(Case, case_id, with_for_update=True)
            if row is None:
                return False
            if row.status == _DELETING:
                return True
            try:
                await self._approvals.delete_for_case(s, case_id)
            except DeletionBlockedError:
                raise CaseDeletionBlockedError from None
            row.status = _DELETING
            row.code = None
            row.closed_at = None
            row.request_text = ""
            row.answer_text = None
            row.answer_sources = None
            row.history = None
            row.model = None
            row.requested_model = None
            # An incoming invoice: the file and everything read from it.
            await s.execute(delete(Invoice).where(Invoice.case_id == case_id))
            await s.execute(
                update(Invoice).where(Invoice.query_case_id == case_id).values(query_case_id=None)
            )
            event = NewEvent(
                id=event_id(case_id, "deleted"),
                case_id=case_id,
                area=row.area,
                kind="case.deleted",
                actor="system",
                code=code,
            )
            await append_event(s, event)
            return True

    async def finish_deletion(self, case_id: uuid.UUID) -> None:
        async with self._db.transaction() as s:
            await s.execute(delete(Case).where(Case.id == case_id, Case.status == _DELETING))

    async def list_deleting(self) -> list[uuid.UUID]:
        async with self._db.transaction() as s:
            rows = await s.scalars(select(Case.id).where(Case.status == _DELETING))
            return list(rows)

    # ----- follow-up work (dispatcher) ------------------------------------------------

    async def list_new(self) -> list[uuid.UUID]:
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Case.id)
                .where(Case.status == "new")
                .order_by(Case.created_at)
                .limit(_LIST_LIMIT)
            )
            return list(rows)

    async def task_of(self, case_id: uuid.UUID) -> str | None:
        async with self._db.transaction() as s:
            return await s.scalar(select(Case.task).where(Case.id == case_id))

    async def hand_over(self, case_id: uuid.UUID, code: str) -> bool:
        """Hand a case to a person if its agent run ended without a result."""
        async with self._db.transaction() as s:
            row = await s.get(Case, case_id, with_for_update=True)
            if row is None or row.status != "new":
                return False
            await self._set_status(s, row, "needs_human", code, key="result")
            return True

    async def settle(self, seen: UnsettledApproval) -> bool:
        """Bring the case in line with its approval, in one transaction.

        Not for approved actions that still wait for their execution.
        """
        status, code = _settled_status(seen)
        async with self._db.transaction() as s:
            row = await s.get(Case, seen.case_id, with_for_update=True)
            if not await self._approvals.settle(s, seen):
                return False
            if row is not None:
                key = f"settled:{seen.id}:{seen.status}:{seen.final_outcome}"
                await self._set_status(s, row, status, code, key=key)
                if self.after_settle is not None:
                    await self.after_settle(s, row, seen)
            return True
