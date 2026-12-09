"""New mails of the agent's mailbox (decision 0060): which of them get an answer proposed."""

import re
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Final, cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.interface import AgentTask, ProposedAction, mail_request
from app.approvals.interface import SEND_MAIL
from app.connectors.interface import (
    ConnectorError,
    Message,
    NotFoundError,
    SourceSystem,
    SystemReader,
    open_reader,
)
from app.core.settings import Settings
from app.workflows.cases import CaseInfo, CaseService, OnCreated
from app.workflows.models import MailCase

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


def store_sender(message: Message) -> OnCreated:
    """Keeps the sender of the mail a case answers, so export and erasure find the case."""

    async def store(session: AsyncSession, case_id: uuid.UUID) -> None:
        session.add(
            MailCase(
                case_id=case_id,
                system=message.source_system,
                message_id=message.external_id[:100],
                sender=message.sender.strip()[:254],
            )
        )

    return store


OpenReader = Callable[[Settings], AbstractAsyncContextManager[SystemReader]]


class MailNotFoundError(Exception):
    """The mail is not in the mailbox (any more)."""


class MailboxNotAvailableError(Exception):
    """The mailbox could not be read; nothing was created."""


# How a person's request for a new mail reaches the agent; the prompt of the task `mail` knows it.
_ORDER: Final = "Auftrag: Schreibe eine neue Mail."


class MailService:
    """The page Mail (decision 0060): an answer on request, a new mail from the form without a
    model, or a new mail the agent writes. Every mail still goes out only after its approval."""

    def __init__(
        self, cases: CaseService, settings: Settings, reader: OpenReader = open_reader
    ) -> None:
        self._cases = cases
        self._settings = settings
        self._open_reader = reader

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
        text = "\n".join([_ORDER, f"An: {', '.join(recipients)}", "Anliegen:", wish.strip()])
        return await self._cases.create(
            user_id=user_id, request_id=request_id, area=MAIL_AREA, text=text, task=MAIL_TASK
        )
