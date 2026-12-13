"""New mails of the agent's mailbox (decision 0060): which of them get an answer proposed."""

import re
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, Final, cast

from sqlalchemy import Date, func, literal_column, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.interface import AgentTask, ProposedAction, mail_request
from app.approvals.interface import MAILBOX_REQUESTER, SEND_MAIL
from app.connectors.interface import (
    ConnectorError,
    Message,
    NotFoundError,
    SourceSystem,
    SystemReader,
    open_reader,
)
from app.core.db import Database, day_start
from app.core.settings import Settings
from app.workflows.cases import CaseInfo, CaseService, OnCreated
from app.workflows.mail_addresses import order_text
from app.workflows.models import Case, Invoice, MailCase

MAIL_TASK: Final[AgentTask] = "mail"
# Mailboxes with labels (decision 0060): there, invoices come only from mails with the label of
# `mailbox_invoice_label`; the mock mailbox has none and takes every attachment, as before. Over
# IMAP, the folder of that name is the label (decision 0061).
LABELED_MAILBOXES: Final = frozenset({"gmail", "imap"})
# Mails of the agent are decided like the rule of send_mail says: in support, by management.
MAIL_AREA: Final = "support"
_NO_REPLY: Final = re.compile(
    r"^(?:no-?reply|do-?not-?reply|mailer-daemon|postmaster)(?:[+._-].*)?$", re.IGNORECASE
)


def reply_skip(message: Message) -> str | None:
    """Why a new mail gets no answer proposed, as a short code; None if it gets one."""
    if message.status != "received":
        return "not_received"
    if message.bulk:
        return "bulk"
    sender = message.sender.strip().lower()
    if _NO_REPLY.match(sender.partition("@")[0]):
        return "no_reply"
    if sender in {item.strip().lower() for item in message.recipients}:
        return "own"
    return None


async def sender_count(db: Database, sender: str) -> int:
    """Cases the mailbox started today for the mails of this sender: answer proposals and
    invoices (decision 0064)."""
    address = sender.strip().lower()
    today = day_start()
    async with db.transaction() as s:
        replies = await s.scalar(
            select(func.count())
            .select_from(MailCase)
            .join(Case, Case.id == MailCase.case_id)
            .where(
                func.lower(MailCase.sender) == address,
                Case.requested_by == MAILBOX_REQUESTER,
                Case.created_at >= today,
            )
        )
        invoices = await s.scalar(
            select(func.count())
            .select_from(Invoice)
            .join(Case, Case.id == Invoice.case_id)
            .where(
                func.lower(Invoice.mail_sender) == address,
                Invoice.source == "mail",
                Case.created_at >= today,
            )
        )
    return (replies or 0) + (invoices or 0)


def _german_day(column: Any) -> Any:
    return sql_cast(func.timezone(literal_column("'Europe/Berlin'"), column), Date)


async def limit_hits(
    db: Database, mails: Sequence[tuple[str, str, str, str]], limit: int | None
) -> set[tuple[str, str]]:
    """Mails (system, number, sender, day received as YYYY-MM-DD) that got no case because
    their sender had reached the daily limit that day (decision 0064)."""
    if limit is None or not mails:
        return set()
    numbers = {number for _, number, _, _ in mails}
    senders = {sender.strip().lower() for _, _, sender, _ in mails}
    async with db.transaction() as s:
        answered = {
            (system, number)
            for system, number in await s.execute(
                select(MailCase.system, MailCase.message_id).where(MailCase.message_id.in_(numbers))
            )
        }
        invoiced = set(
            await s.scalars(
                select(Invoice.mail_message_id).where(Invoice.mail_message_id.in_(numbers))
            )
        )
        days: Counter[tuple[str, str]] = Counter()
        for sender, day, count in await s.execute(
            select(func.lower(MailCase.sender), _german_day(Case.created_at), func.count())
            .join(Case, Case.id == MailCase.case_id)
            .where(func.lower(MailCase.sender).in_(senders), Case.requested_by == MAILBOX_REQUESTER)
            .group_by(func.lower(MailCase.sender), _german_day(Case.created_at))
        ):
            days[(sender, day.isoformat())] += count
        for sender, day, count in await s.execute(
            select(func.lower(Invoice.mail_sender), _german_day(Case.created_at), func.count())
            .join(Case, Case.id == Invoice.case_id)
            .where(func.lower(Invoice.mail_sender).in_(senders), Invoice.source == "mail")
            .group_by(func.lower(Invoice.mail_sender), _german_day(Case.created_at))
        ):
            days[(sender, day.isoformat())] += count
    return {
        (system, number)
        for system, number, sender, day in mails
        if (system, number) not in answered
        and number not in invoiced
        and days[(sender.strip().lower(), day)] >= limit
    }


def store_sender(message: Message) -> OnCreated:
    """Keeps the sender of the mail a case answers, so export and erasure find the case."""

    async def store(session: AsyncSession, case_id: uuid.UUID) -> None:
        session.add(
            MailCase(
                case_id=case_id,
                system=message.source_system,
                message_id=message.external_id[:100],
                sender=message.sender.strip()[:254],
                authenticated=message.authenticated,
            )
        )

    return store


OpenReader = Callable[[Settings], AbstractAsyncContextManager[SystemReader]]


class MailNotFoundError(Exception):
    """The mail is not in the mailbox (any more)."""


class MailboxNotAvailableError(Exception):
    """The mailbox could not be read; nothing was created."""


class MailService:
    """The page Mail (decision 0060): an answer on request, a new mail from the form without a
    model, or a new mail the agent writes. Every mail still goes out only after its approval."""

    def __init__(
        self,
        cases: CaseService,
        settings: Settings,
        reader: OpenReader = open_reader,
        db: Database | None = None,
    ) -> None:
        """`db`: for the hint that a sender reached the daily limit (decision 0064)."""
        self._cases = cases
        self._settings = settings
        self._open_reader = reader
        self._db = db

    async def limit_hits(self, mails: Sequence[tuple[str, str, str, str]]) -> set[tuple[str, str]]:
        """See `limit_hits`; without a database, none."""
        if self._db is None:
            return set()
        return await limit_hits(self._db, mails, self._settings.agent_requests_per_sender_day)

    async def reply(
        self, user_id: uuid.UUID, request_id: uuid.UUID, system: str, message_id: str
    ) -> CaseInfo:
        """`Antwort entwerfen`: the agent drafts an answer to this mail, also to one it let go.
        Raises MailNotFoundError or MailboxNotAvailableError."""
        try:
            async with self._open_reader(self._settings) as reader:
                message = await reader.get_message(cast("SourceSystem", system), message_id)
        except NotFoundError:
            raise MailNotFoundError from None
        except ConnectorError:
            raise MailboxNotAvailableError from None
        return await self._cases.create(
            user_id=user_id,
            request_id=request_id,
            area=MAIL_AREA,
            text=mail_request(message),
            task=MAIL_TASK,
            on_created=store_sender(message),
            limited=True,
        )

    async def write(
        self, user_id: uuid.UUID, request_id: uuid.UUID, args: dict[str, object]
    ) -> CaseInfo:
        """A new mail from the form, without a model: it waits for the approval at once."""
        subject = " ".join(str(args.get("subject", "")).split())[:200]
        return await self._cases.create_proposal(
            user_id=user_id,
            request_id=request_id,
            area=MAIL_AREA,
            text=f"Neue Mail aus dem Formular: {subject or '(ohne Betreff)'}",
            task=MAIL_TASK,
            proposal=ProposedAction(
                action=SEND_MAIL,
                args=args | {"in_reply_to": None},
                reason="Im Formular geschrieben, ohne KI.",
            ),
        )

    async def draft(
        self, user_id: uuid.UUID, request_id: uuid.UUID, recipients: list[str], wish: str
    ) -> CaseInfo:
        """A new mail the agent writes from a short description; a person approves it."""
        return await self._cases.create(
            user_id=user_id,
            request_id=request_id,
            area=MAIL_AREA,
            text=order_text(recipients, wish),
            task=MAIL_TASK,
            limited=True,
        )
