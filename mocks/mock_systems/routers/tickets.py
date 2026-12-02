"""Mock ticket system: read, list, create, comment, change state and assignee."""

from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep, found
from mock_systems.models import SupportTicket, TicketComment, ticket_no_seq, utc_now
from mock_systems.schemas import CommentIn, Page, TicketIn, TicketOut, TicketPatch

router = APIRouter(prefix="/tickets", tags=["tickets"])


async def _load(session: AsyncSession, ticket_no: str) -> SupportTicket:
    ticket = await session.get(
        SupportTicket, ticket_no, options=[selectinload(SupportTicket.comments)]
    )
    return found(ticket, "ticket")


@router.get("")
async def list_tickets(
    sessions: SessionsDep,
    after: Annotated[str, Query(max_length=64)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[TicketOut]:
    """All tickets with comments, page by page in the order of their numbers."""
    stmt = (
        select(SupportTicket)
        .options(selectinload(SupportTicket.comments))
        .order_by(SupportTicket.ticket_no)
        .limit(limit)
    )
    if after:
        stmt = stmt.where(SupportTicket.ticket_no > after)
    async with sessions.begin() as session:
        rows = await session.scalars(stmt)
        return Page[TicketOut](items=[TicketOut.model_validate(row) for row in rows])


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
