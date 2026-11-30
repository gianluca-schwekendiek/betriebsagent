"""Mock ticket system: read, create, comment, change state and assignee."""

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep, found
from mock_systems.models import SupportTicket, TicketComment, ticket_no_seq, utc_now
from mock_systems.schemas import CommentIn, TicketIn, TicketOut, TicketPatch

router = APIRouter(prefix="/tickets", tags=["tickets"])


async def _load(session: AsyncSession, ticket_no: str) -> SupportTicket:
    ticket = await session.get(
        SupportTicket, ticket_no, options=[selectinload(SupportTicket.comments)]
    )
    return found(ticket, "ticket")


@router.get("/{ticket_no}")
async def get_ticket(ticket_no: str, sessions: SessionsDep) -> TicketOut:
    async with sessions.begin() as session:
        return TicketOut.model_validate(await _load(session, ticket_no))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_ticket(data: TicketIn, sessions: SessionsDep) -> TicketOut:
    async with sessions.begin() as session:
        number = await session.scalar(select(ticket_no_seq.next_value()))
        ticket = SupportTicket(
            ticket_no=f"T-{number}", state="open", comments=[], **data.model_dump()
        )
        session.add(ticket)
        await session.flush()
        return TicketOut.model_validate(ticket)


@router.post("/{ticket_no}/comments", status_code=status.HTTP_201_CREATED)
async def add_comment(ticket_no: str, data: CommentIn, sessions: SessionsDep) -> TicketOut:
    async with sessions.begin() as session:
        ticket = await _load(session, ticket_no)
        ticket.comments.append(TicketComment(author=data.author, body=data.body))
        ticket.updated_at = utc_now()
        await session.flush()
        return TicketOut.model_validate(ticket)


@router.patch("/{ticket_no}")
async def change_ticket(ticket_no: str, data: TicketPatch, sessions: SessionsDep) -> TicketOut:
    async with sessions.begin() as session:
        ticket = await _load(session, ticket_no)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(ticket, field, value)
        ticket.updated_at = utc_now()
        await session.flush()
        return TicketOut.model_validate(ticket)
