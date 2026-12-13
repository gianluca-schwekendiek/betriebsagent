"""Conversations: messages start triage cases, and the agent's replies follow their state.

The database is the only queue: a message that is not settled is checked again until its case has
reached a final state, also after a restart. Replies have fixed IDs per state, so a repeated round
never writes a reply twice.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, cast

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.interface import AgentTask, ChatTurn
from app.approvals.interface import ApprovalInfo, ApprovalService
from app.channels.models import Conversation, Message, PhoneCall, SlackLink, SlackLinkCode
from app.channels.render import AI_NOTICE, Reply, reply_for
from app.channels.types import (
    AccountNotActiveError,
    Channel,
    ConversationBusyError,
    ConversationInfo,
    ConversationNotFoundError,
    ConversationSummary,
    InvalidMessageError,
    KeepAccount,
    MessageConflictError,
    MessageInfo,
    MessageSource,
    Outgoing,
    Role,
)
from app.core.db import Database
from app.core.settings import CurrentSettings, Settings
from app.workflows.interface import (
    MAX_REQUEST_LENGTH,
    CaseConflictError,
    CaseInfo,
    CaseRecords,
    CaseService,
)

log = logging.getLogger("app.channels")

# The reply of the agent for one state of a case; None while the agent is still working.
Render = Callable[[CaseInfo, ApprovalInfo | None], Reply | None]

_TITLE_LENGTH: Final = 120
_FOLLOW_LIMIT: Final = 200
_LIST_LIMIT: Final = 100
# Earlier messages the agent sees; the notice and error replies are not part of the conversation.
_HISTORY_KINDS: Final = frozenset({"request", "answer", "proposal", "result", "handover"})
_FINAL: Final = frozenset({"completed", "needs_human"})


def _valid(text: str) -> str:
    if not text.strip() or len(text) > MAX_REQUEST_LENGTH or "\x00" in text:
        raise InvalidMessageError
    return text


def _title(text: str) -> str:
    return text.strip().splitlines()[0][:_TITLE_LENGTH]


def _message_info(row: Message) -> MessageInfo:
    return MessageInfo(
        id=row.id,
        role=cast("Role", row.role),
        kind=row.kind,
        text=row.text,
        sources=tuple(MessageSource(**source) for source in row.sources or ()),
        case_id=row.case_id,
        approval_id=row.approval_id,
        created_at=row.created_at,
        model=row.model,
    )


def _summary(
    row: Conversation, messages: Sequence[Message], waiting: Collection[uuid.UUID]
) -> ConversationSummary:
    """`waiting`: the cases with an approval a person still has to decide."""
    return ConversationSummary(
        id=row.id,
        channel=cast("Channel", row.channel),
        title=row.title,
        created_at=row.created_at,
        updated_at=row.updated_at,
        busy=_busy(messages),
        waiting_approval=any(m.case_id in waiting for m in messages if m.case_id is not None),
    )


def _busy(messages: Sequence[Message]) -> bool:
    """The last message of the person still waits for its first reply."""
    requests = [m for m in messages if m.role == "user"]
    return bool(requests) and not requests[-1].settled and requests[-1].reported is None


def history_of(messages: Sequence[Message], before_seq: int, settings: Settings) -> list[ChatTurn]:
    """The last messages before one message, within the configured number and length."""
    turns = [
        ChatTurn(role="agent" if m.role == "agent" else "user", text=m.text)
        for m in messages
        if m.seq < before_seq and m.kind in _HISTORY_KINDS
    ]
    if settings.chat_history_messages <= 0:
        return []
    turns = turns[-settings.chat_history_messages :]
    while turns and sum(len(turn.text) for turn in turns) > settings.chat_history_chars:
        turns.pop(0)
    return turns


@dataclass(frozen=True, slots=True, kw_only=True)
class _CaseInputs:
    owner_id: uuid.UUID
    text: str
    history: list[ChatTurn]
    model: str | None


async def _db_now(session: AsyncSession) -> datetime:
    now: datetime = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    return now


class ConversationService:
    """Conversations of the person who is signed in; nobody else sees their content.

    One service follows the conversations of its channels: by default the chat channels with the
    triage task. The phone has its own (decision 0038): its own task, notice and replies.
    """

    def __init__(
        self,
        db: Database,
        settings: Settings,
        cases: CaseService,
        approvals: ApprovalService,
        *,
        wake: Callable[[], None],
        keep_account: KeepAccount,
        area: str = "support",
        task: AgentTask = "triage",
        notice: str = AI_NOTICE,
        render: Render = reply_for,
        channels: Collection[Channel] = ("web", "slack"),
        current: CurrentSettings | None = None,
    ) -> None:
        """`current` gives the history limits an admin changed (decision 0046)."""
        self._db = db
        self._settings = settings
        self._current = current
        self._cases = cases
        self._records = CaseRecords(db)
        self._approvals = approvals
        self._wake = wake
        self._keep_account = keep_account
        self._area = area
        self._task: AgentTask = task
        self._notice = notice
        self._render = render
        self._channels = tuple(channels)

    # ----- reading --------------------------------------------------------------------

    async def list_for(self, owner_id: uuid.UUID) -> list[ConversationSummary]:
        async with self._db.transaction() as s:
            rows = list(
                await s.scalars(
                    select(Conversation)
                    .where(Conversation.owner_id == owner_id)
                    .order_by(Conversation.updated_at.desc())
                    .limit(_LIST_LIMIT)
                )
            )
            messages: dict[uuid.UUID, list[Message]] = {row.id: [] for row in rows}
            if rows:
                found = await s.scalars(
                    select(Message)
                    .where(Message.conversation_id.in_(messages))
                    .order_by(Message.seq)
                )
                for message in found:
                    messages[message.conversation_id].append(message)
        waiting = await self._waiting(m for ms in messages.values() for m in ms)
        return [_summary(row, messages[row.id], waiting) for row in rows]

    async def _waiting(self, messages: Iterable[Message]) -> set[uuid.UUID]:
        """The cases of these messages with an open approval that has not expired."""
        case_ids = {m.case_id for m in messages if m.case_id is not None}
        now = datetime.now(UTC)
        return {
            approval.case_id
            for approval in await self._approvals.list_for_cases(case_ids)
            if approval.status == "pending" and approval.expires_at > now
        }

    async def _messages(self, session: AsyncSession, conversation_id: uuid.UUID) -> list[Message]:
        rows = await session.scalars(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)
        )
        return list(rows)

    async def get(self, owner_id: uuid.UUID, conversation_id: uuid.UUID) -> ConversationInfo:
        async with self._db.transaction() as s:
            row = await s.get(Conversation, conversation_id)
            if row is None or row.owner_id != owner_id:
                raise ConversationNotFoundError
            messages = await self._messages(s, conversation_id)
        summary = _summary(row, messages, await self._waiting(messages))
        return ConversationInfo(
            id=summary.id,
            channel=summary.channel,
            title=summary.title,
            created_at=summary.created_at,
            updated_at=summary.updated_at,
            busy=summary.busy,
            waiting_approval=summary.waiting_approval,
            messages=tuple(_message_info(m) for m in messages),
            model=row.model,
        )

    async def recent_message_numbers(self, owner_id: uuid.UUID, seconds: int) -> frozenset[int]:
        """Sequence numbers of the messages of the last seconds in the person's own conversations
        (live data). A window for the same reason as `AuditService.recent_event_numbers`."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Message.seq)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.owner_id == owner_id,
                    Message.created_at >= func.now() - timedelta(seconds=seconds),
                )
            )
            return frozenset(rows)

    async def find_by_ref(self, external_ref: str) -> tuple[uuid.UUID, uuid.UUID] | None:
        """ID and owner of the conversation at this place in a channel, for example a thread."""
        async with self._db.transaction() as s:
            row = await s.scalar(
                select(Conversation).where(Conversation.external_ref == external_ref)
            )
            return (row.id, row.owner_id) if row is not None else None

    async def undelivered(self, channel: Channel, limit: int = 50) -> list[Outgoing]:
        """Replies in conversations of a channel that have not been sent yet, oldest first."""
        async with self._db.transaction() as s:
            rows = await s.execute(
                select(Message, Conversation)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.channel == channel,
                    Conversation.external_ref.is_not(None),
                    Message.role == "agent",
                    Message.delivered_at.is_(None),
                )
                .order_by(Message.seq)
                .limit(limit)
            )
            return [
                Outgoing(
                    message_id=message.id,
                    conversation_id=conversation.id,
                    owner_id=conversation.owner_id,
                    external_ref=conversation.external_ref or "",
                    kind=message.kind,
                    text=message.text,
                    sources=tuple(MessageSource(**source) for source in message.sources or ()),
                    approval_id=message.approval_id,
                )
                for message, conversation in rows
            ]

    async def mark_delivered(self, message_id: uuid.UUID, external_ts: str | None) -> None:
        """Sent, or given up. After a crash before this, the reply is sent once more."""
        async with self._db.transaction() as s:
            await s.execute(
                update(Message)
                .where(Message.id == message_id)
                .values(delivered_at=await _db_now(s), external_ts=external_ts)
            )

    # ----- writing --------------------------------------------------------------------

    async def start(
        self,
        *,
        owner_id: uuid.UUID,
        request_id: uuid.UUID,
        text: str,
        channel: Channel = "web",
        external_ref: str | None = None,
        external_ts: str | None = None,
        model: str | None = None,
    ) -> ConversationInfo:
        """A new conversation: the notice that an AI answers, then the first message.

        A conversation that already exists at the same place in the channel is continued, for
        example when two messages of a new Slack thread arrive at the same time. `model`: see
        `post`.
        """
        _valid(text)
        conversation_id = uuid.uuid5(owner_id, f"conversation:{request_id}")
        await self._within_limit(owner_id, uuid.uuid5(owner_id, f"message:{request_id}"))
        async with self._keep_account(owner_id), self._db.transaction() as s:
            created = await s.scalar(
                insert(Conversation)
                .values(
                    id=conversation_id,
                    channel=channel,
                    owner_id=owner_id,
                    area=self._area,
                    external_ref=external_ref,
                    title=_title(text),
                    model=model,
                )
                .on_conflict_do_nothing()
                .returning(Conversation.id)
            )
            if created is not None:
                s.add(
                    Message(
                        id=uuid.uuid5(conversation_id, "notice"),
                        conversation_id=conversation_id,
                        role="agent",
                        kind="notice",
                        text=self._notice,
                        settled=True,
                    )
                )
            elif await s.get(Conversation, conversation_id) is None and external_ref is not None:
                existing = await s.scalar(
                    select(Conversation).where(Conversation.external_ref == external_ref)
                )
                if existing is None or existing.owner_id != owner_id:
                    raise ConversationNotFoundError
                conversation_id = existing.id
        return await self.post(
            owner_id=owner_id,
            conversation_id=conversation_id,
            request_id=request_id,
            text=text,
            external_ts=external_ts,
            model=model,
        )

    async def post(
        self,
        *,
        owner_id: uuid.UUID,
        conversation_id: uuid.UUID,
        request_id: uuid.UUID,
        text: str,
        external_ts: str | None = None,
        model: str | None = None,
    ) -> ConversationInfo:
        """Add a message and start its case. The same request ID never adds a second message.

        Message and case are stored while the account is held, so an erasure of the person
        cannot finish in between and leave content behind. `model` is the model the person chose
        (decision 0054); it stays with the conversation for the next messages. The caller checks
        that it may be chosen; channels without a choice send None, the task's model.
        """
        _valid(text)
        message_id = uuid.uuid5(owner_id, f"message:{request_id}")
        await self._within_limit(owner_id, message_id)
        async with self._keep_account(owner_id):
            async with self._db.transaction() as s:
                conversation = await s.get(Conversation, conversation_id, with_for_update=True)
                if conversation is None or conversation.owner_id != owner_id:
                    raise ConversationNotFoundError
                existing = await s.get(Message, message_id)
                if existing is not None:
                    if (existing.conversation_id, existing.text) != (conversation_id, text):
                        raise MessageConflictError
                else:
                    if _busy(await self._messages(s, conversation_id)):
                        raise ConversationBusyError
                    s.add(
                        Message(
                            id=message_id,
                            conversation_id=conversation_id,
                            role="user",
                            kind="request",
                            text=text,
                            external_ts=external_ts,
                        )
                    )
                    conversation.model = model
                    conversation.updated_at = await _db_now(s)
            inputs = await self._case_inputs(message_id)
            if inputs is not None:
                await self._create_case(message_id, inputs, limited=True)
        self._wake()
        return await self.get(owner_id, conversation_id)

    async def _within_limit(self, owner_id: uuid.UUID, message_id: uuid.UUID) -> None:
        """A new message only while the person is within the daily limit (decision 0064); a
        repeated one is answered as before. Raises DailyLimitReachedError."""
        async with self._db.transaction() as s:
            if await s.get(Message, message_id) is not None:
                return
        await self._cases.check_daily_limit(owner_id)

    async def _case_inputs(self, message_id: uuid.UUID) -> _CaseInputs | None:
        """Owner, text, history and chosen model for the case of a message; None if it needs no
        case. While a message waits for its case, no other can be added, so the model of the
        conversation is still the one chosen with it."""
        settings = self._settings if self._current is None else await self._current()
        async with self._db.transaction() as s:
            message = await s.get(Message, message_id)
            if message is None or message.case_id is not None or message.settled:
                return None
            conversation = await s.get_one(Conversation, message.conversation_id)
            history = history_of(await self._messages(s, conversation.id), message.seq, settings)
            return _CaseInputs(
                owner_id=conversation.owner_id,
                text=message.text,
                history=history,
                model=conversation.model,
            )

    async def _create_case(
        self, message_id: uuid.UUID, inputs: _CaseInputs, *, limited: bool = False
    ) -> None:
        """Creating is idempotent: the request ID of the case is the ID of the message. After a
        crash, an accepted message gets its case without a new check of the daily limit."""
        info = await self._cases.create(
            user_id=inputs.owner_id,
            request_id=message_id,
            area=self._area,
            text=inputs.text,
            task=self._task,
            history=inputs.history,
            model=inputs.model,
            limited=limited,
        )
        async with self._db.transaction() as s:
            await s.execute(update(Message).where(Message.id == message_id).values(case_id=info.id))

    async def _start_case(self, message_id: uuid.UUID) -> None:
        """Create the case of a message again after a crash."""
        inputs = await self._case_inputs(message_id)
        if inputs is None:
            return
        async with self._keep_account(inputs.owner_id):
            await self._create_case(message_id, inputs)
        self._wake()

    # ----- replies --------------------------------------------------------------------

    async def follow_once(self) -> int:
        """Write the replies for all cases whose state changed. Returns the number of replies.

        All open messages are checked page by page, so messages that wait for a decision for
        days never keep newer ones from being answered.
        """
        written, after = 0, 0
        while True:
            async with self._db.transaction() as s:
                pending = list(
                    await s.scalars(
                        select(Message)
                        .join(Conversation, Conversation.id == Message.conversation_id)
                        .where(
                            Conversation.channel.in_(self._channels),
                            Message.role == "user",
                            Message.settled.is_(False),
                            Message.seq > after,
                        )
                        .order_by(Message.seq)
                        .limit(_FOLLOW_LIMIT)
                    )
                )
            if not pending:
                return written
            written += await self._follow(pending)
            after = pending[-1].seq

    async def follow_conversation(self, conversation_id: uuid.UUID) -> int:
        """Write the replies of one conversation now, for a channel that waits for them."""
        async with self._db.transaction() as s:
            pending = list(
                await s.scalars(
                    select(Message)
                    .join(Conversation, Conversation.id == Message.conversation_id)
                    .where(
                        Conversation.id == conversation_id,
                        Conversation.channel.in_(self._channels),
                        Message.role == "user",
                        Message.settled.is_(False),
                    )
                    .order_by(Message.seq)
                )
            )
        return await self._follow(pending) if pending else 0

    async def undelivered_replies(self, message_id: uuid.UUID) -> list[Outgoing]:
        """The replies to one message that have not been delivered yet, oldest first.

        Replies to earlier messages, for example the result of an approval, are not among them.
        """
        async with self._db.transaction() as s:
            request = await s.get(Message, message_id)
            if request is None or request.case_id is None:
                return []
            rows = await s.execute(
                select(Message, Conversation)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.id == request.conversation_id,
                    Message.role == "agent",
                    Message.case_id == request.case_id,
                    Message.delivered_at.is_(None),
                )
                .order_by(Message.seq)
            )
            return [
                Outgoing(
                    message_id=message.id,
                    conversation_id=conversation.id,
                    owner_id=conversation.owner_id,
                    external_ref=conversation.external_ref or "",
                    kind=message.kind,
                    text=message.text,
                    sources=tuple(MessageSource(**source) for source in message.sources or ()),
                    approval_id=message.approval_id,
                )
                for message, conversation in rows
            ]

    async def _follow(self, pending: Sequence[Message]) -> int:
        for message in pending:
            if message.case_id is None:
                await self._recover(message.id)
        case_ids = [m.case_id for m in pending if m.case_id is not None]
        cases = await self._records.get_many(case_ids)
        approvals = _by_case(await self._approvals.list_for_cases(case_ids))
        written = 0
        for message in pending:
            if message.case_id is None:
                continue
            info = cases.get(message.case_id)
            if await self._reply(message, info, approvals.get(message.case_id)):
                written += 1
        return written

    async def _recover(self, message_id: uuid.UUID) -> None:
        try:
            await self._start_case(message_id)
        except CaseConflictError:
            # The case existed and was deleted; nothing can follow any more.
            await self._settle_with(message_id, "gone", Reply(kind="error", text=_GONE))
        except AccountNotActiveError:
            # The person was deleted or deactivated; their conversations follow the erasure.
            await self._settle_with(message_id, "gone", Reply(kind="error", text=_GONE))
        except Exception as exc:  # the next round tries again
            log.error("starting a case failed error=%s", type(exc).__name__)

    async def _reply(
        self, message: Message, info: CaseInfo | None, approval: ApprovalInfo | None
    ) -> bool:
        if info is None:
            return await self._settle_with(message.id, "gone", Reply(kind="error", text=_GONE))
        reply = self._render(info, approval)
        stage = f"{info.status}:{info.code}"
        if reply is None or stage == message.reported:
            # Nothing new: no transaction and no lock for messages that wait for a decision.
            return False
        return await self._write(message.id, stage, reply, settled=info.status in _FINAL)

    async def _settle_with(self, message_id: uuid.UUID, stage: str, reply: Reply) -> bool:
        return await self._write(message_id, stage, reply, settled=True)

    async def _write(
        self, message_id: uuid.UUID, stage: str, reply: Reply, *, settled: bool
    ) -> bool:
        """Store one reply per state of the case, together with the new state of the message."""
        async with self._db.transaction() as s:
            message = await s.get(Message, message_id, with_for_update=True)
            if message is None or message.settled or message.reported == stage:
                return False
            s.add(
                Message(
                    id=uuid.uuid5(message_id, f"reply:{stage}"),
                    conversation_id=message.conversation_id,
                    role="agent",
                    kind=reply.kind,
                    text=reply.text,
                    sources=reply.sources,
                    case_id=message.case_id,
                    approval_id=reply.approval_id,
                    model=reply.model,
                    settled=True,
                )
            )
            message.reported = stage
            message.settled = settled
            await s.execute(
                update(Conversation)
                .where(Conversation.id == message.conversation_id)
                .values(updated_at=await _db_now(s))
            )
            return True


_GONE: Final = "Zu dieser Nachricht gibt es keinen Vorgang mehr."


def _by_case(approvals: Sequence[ApprovalInfo]) -> dict[uuid.UUID, ApprovalInfo]:
    """One approval per case: there is at most one run with one proposal."""
    return {approval.case_id: approval for approval in approvals}


class ConversationRecords:
    """Export and deletion of conversations for the privacy module; needs no other service."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def export_by_owner(self, owner_id: uuid.UUID) -> list[dict[str, object]]:
        async with self._db.transaction() as s:
            rows = list(
                await s.scalars(
                    select(Conversation)
                    .where(Conversation.owner_id == owner_id)
                    .order_by(Conversation.created_at)
                )
            )
            result: list[dict[str, object]] = []
            for row in rows:
                messages = await s.scalars(
                    select(Message).where(Message.conversation_id == row.id).order_by(Message.seq)
                )
                result.append(
                    {
                        "id": row.id,
                        "channel": row.channel,
                        "title": row.title,
                        "created_at": row.created_at,
                        "messages": [
                            {
                                "role": m.role,
                                "kind": m.kind,
                                "text": m.text,
                                "case_id": m.case_id,
                                "created_at": m.created_at,
                            }
                            for m in messages
                        ],
                    }
                )
            return result

    async def export_slack_link(self, owner_id: uuid.UUID) -> dict[str, object] | None:
        async with self._db.transaction() as s:
            row = await s.get(SlackLink, owner_id)
            if row is None:
                return None
            return {
                "team_id": row.team_id,
                "slack_user_id": row.slack_user_id,
                "created_at": row.created_at,
            }

    async def owners_of_caller(self, caller_hmac: str) -> list[uuid.UUID]:
        """The pseudonyms of the calls from one number (decision 0038), oldest first."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(PhoneCall.owner_id)
                .where(PhoneCall.caller_hmac == caller_hmac, PhoneCall.owner_id.is_not(None))
                .order_by(PhoneCall.created_at)
            )
            return [owner for owner in rows if owner is not None]

    async def callers_among(self, user_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
        """Which of these IDs are pseudonyms of calls, for showing them as callers."""
        if not user_ids:
            return set()
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(PhoneCall.owner_id).where(PhoneCall.owner_id.in_(user_ids))
            )
            return {owner for owner in rows if owner is not None}

    async def export_call(self, owner_id: uuid.UUID) -> dict[str, object] | None:
        """What is known about the call itself; its content is in the conversation."""
        async with self._db.transaction() as s:
            row = await s.scalar(select(PhoneCall).where(PhoneCall.owner_id == owner_id))
            if row is None:
                return None
            return {
                "session_id": row.session_id,
                "questions": row.questions,
                "outcome": row.outcome,
                "created_at": row.created_at,
                "ended_at": row.ended_at,
            }

    async def delete_by_owner(self, owner_id: uuid.UUID) -> int:
        """Delete all conversations of a person with their messages, the Slack link and, for a
        caller, the call."""
        async with self._db.transaction() as s:
            await s.execute(delete(SlackLinkCode).where(SlackLinkCode.user_id == owner_id))
            await s.execute(delete(SlackLink).where(SlackLink.user_id == owner_id))
            await s.execute(delete(PhoneCall).where(PhoneCall.owner_id == owner_id))
            result = await s.execute(
                delete(Conversation)
                .where(Conversation.owner_id == owner_id)
                .returning(Conversation.id)
            )
            return len(result.all())

    async def delete_inactive(self, older_than: timedelta) -> int:
        """Delete conversations without a message for longer than the period. A call goes, with
        the HMAC of the caller's number, once its conversation is gone and it started before the
        period; until then, export and erasure per number still find the content.

        A later state of a case, for example its approval, adds a message, so the conversation
        lasts about as long as its cases.
        """
        async with self._db.transaction() as s:
            cutoff = func.clock_timestamp() - older_than
            result = await s.execute(
                delete(Conversation)
                .where(Conversation.updated_at <= cutoff)
                .returning(Conversation.id)
            )
            await s.execute(
                delete(PhoneCall).where(
                    PhoneCall.conversation_id.is_(None), PhoneCall.created_at <= cutoff
                )
            )
            return len(result.all())


class ConversationRuntime:
    """Follows the cases of all conversations in the API process."""

    def __init__(self, service: ConversationService, interval_seconds: float) -> None:
        self._service = service
        self._interval_seconds = interval_seconds
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run_forever())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run_forever(self) -> None:
        while True:
            try:
                await self._service.follow_once()
            except Exception as exc:  # try again in the next round
                log.error("following the conversations failed error=%s", type(exc).__name__)
            await asyncio.sleep(self._interval_seconds)
