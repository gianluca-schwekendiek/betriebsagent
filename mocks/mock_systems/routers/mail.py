"""Mock mailbox of the agent: received messages with attachments, drafts and sent mails
(decision 0060). Nothing leaves the mock: "sent" only files the mail in the folder `sent`."""

import hashlib
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep, found
from mock_systems.models import MailAttachment, MailMessage, message_no_seq
from mock_systems.schemas import (
    InboxMessageIn,
    MessageOut,
    MessageWithContentOut,
    OutgoingIn,
    Page,
)

router = APIRouter(prefix="/mail", tags=["mail"])

AGENT_ADDRESS = "postfach@agent.beispiel.test"


async def _create(session: AsyncSession, message: MailMessage) -> MailMessage:
    """Numbers the message; an answer joins the conversation of the message it answers."""
    if message.in_reply_to is not None:
        parent = found(await session.get(MailMessage, message.in_reply_to), "message")
        message.thread_no = parent.thread_no
    number = await session.scalar(select(message_no_seq.next_value()))
    message.message_no = f"M-{number}"
    if message.in_reply_to is None:
        message.thread_no = message.message_no
    session.add(message)
    await session.flush()
    return message


def _outgoing(folder: str, data: OutgoingIn) -> MailMessage:
    return MailMessage(
        folder=folder,
        sender=AGENT_ADDRESS,
        recipients=data.recipients,
        cc=data.cc,
        subject=data.subject,
        body=data.body,
        in_reply_to=data.in_reply_to,
        attachments=[],
    )


@router.get("/messages")
async def list_messages(
    sessions: SessionsDep,
    folder: Literal["inbox", "drafts", "sent"] = "inbox",
    after: Annotated[str, Query(max_length=20)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[MessageOut]:
    """Messages of a folder in the order of their numbers, after the given number, without
    attachment contents."""
    stmt = (
        select(MailMessage)
        .where(MailMessage.folder == folder)
        .options(selectinload(MailMessage.attachments))
        # Numbers in numeric order: "M-10000" comes after "M-9999".
        .order_by(func.length(MailMessage.message_no), MailMessage.message_no)
        .limit(limit)
    )
    if after:
        length = func.length(MailMessage.message_no)
        stmt = stmt.where(
            or_(
                length > len(after),
                (length == len(after)) & (MailMessage.message_no > after),
            )
        )
    async with sessions.begin() as session:
        rows = await session.scalars(stmt)
        return Page[MessageOut](items=[MessageOut.model_validate(row) for row in rows])


@router.get("/messages/{message_no}")
async def get_message(message_no: str, sessions: SessionsDep) -> MessageWithContentOut:
    async with sessions.begin() as session:
        row = found(
            await session.get(
                MailMessage, message_no, options=[selectinload(MailMessage.attachments)]
            ),
            "message",
        )
        return MessageWithContentOut.model_validate(row)


@router.post("/inbox", status_code=status.HTTP_201_CREATED)
async def deliver(data: InboxMessageIn, sessions: SessionsDep) -> MessageOut:
    """Test helper: a message from outside arrives in the agent's inbox."""
    async with sessions.begin() as session:
        message = await _create(
            session,
            MailMessage(
                folder="inbox",
                sender=data.sender,
                recipients=[AGENT_ADDRESS],
                cc=data.cc,
                subject=data.subject,
                body=data.body,
                in_reply_to=data.in_reply_to,
                bulk=data.bulk,
                authenticated=data.authenticated,
                labels=data.labels,
                attachments=[
                    MailAttachment(
                        position=index,
                        file_name=item.file_name,
                        media_type=item.media_type,
                        size=len(item.content),
                        sha256=hashlib.sha256(item.content).hexdigest(),
                        content=item.content,
                    )
                    for index, item in enumerate(data.attachments, start=1)
                ],
            ),
        )
        return MessageOut.model_validate(message)


@router.post("/drafts", status_code=status.HTTP_201_CREATED)
async def create_draft(data: OutgoingIn, sessions: SessionsDep) -> MessageOut:
    """A draft from the agent's mailbox; it is not sent."""
    async with sessions.begin() as session:
        message = await _create(session, _outgoing("drafts", data))
        return MessageOut.model_validate(message)


@router.post("/sent", status_code=status.HTTP_201_CREATED)
async def send(data: OutgoingIn, sessions: SessionsDep) -> MessageOut:
    """A mail the agent sends; the mock only files it in `sent`."""
    async with sessions.begin() as session:
        message = await _create(session, _outgoing("sent", data))
        return MessageOut.model_validate(message)
