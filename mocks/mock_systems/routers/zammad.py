"""A small Zammad (decision 0053): the part of its REST API the pipeline template uses.

Paths, fields and the header `Authorization: Token token=…` follow the Zammad documentation
(api/ticket, api/ticket/articles, api/intro). Tickets come as with `?expand=true`: state, priority
and group by name. Only test data; the token is the mocks' token. The agent's user has ID 3.
"""

import re
import secrets
from datetime import datetime
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mock_systems.deps import SessionsDep, found
from mock_systems.models import (
    ZammadArticle,
    ZammadTicket,
    utc_now,
    zammad_article_seq,
    zammad_ticket_seq,
)

_PREFIX: Final = "Token token="
_AGENT_USER: Final = 3
State = Literal["new", "open", "pending reminder", "pending close", "closed", "merged"]
Priority = Literal["1 low", "2 normal", "3 high"]


def require_zammad_token(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> None:
    expected: str = request.app.state.token
    given = authorization.removeprefix(_PREFIX) if authorization else ""
    if not (authorization or "").startswith(_PREFIX) or not secrets.compare_digest(
        given.encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="authentication failed")


router = APIRouter(
    prefix="/zammad/api/v1", tags=["zammad"], dependencies=[Depends(require_zammad_token)]
)


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore")


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str
    group: str
    state: str
    priority: str
    owner_id: int
    created_at: datetime
    updated_at: datetime


class ArticleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    body: str
    internal: bool
    sender: str
    created_by_id: int
    created_at: datetime


class ArticleIn(_In):
    subject: str | None = Field(default=None, max_length=200)
    body: str = Field(default="", max_length=20_000)
    type: str = "note"
    internal: bool = False


class TicketIn(_In):
    title: str = Field(min_length=1, max_length=200)
    group: str = Field(default="Users", min_length=1, max_length=60)
    priority: Priority = "2 normal"
    article: ArticleIn | None = None


class TicketUpdate(_In):
    state: State | None = None
    owner_id: int | None = Field(default=None, ge=1)
    priority: Priority | None = None


class NewArticle(_In):
    ticket_id: int = Field(ge=1)
    body: str = Field(min_length=1, max_length=20_000)
    type: str = "note"
    internal: bool = False


async def _ticket(session: AsyncSession, ticket_id: int) -> ZammadTicket:
    return found(await session.get(ZammadTicket, ticket_id), "ticket")


# The one search the template sends (api/intro: search, sort_by, order_by, page, per_page): all
# tickets from an ID on, by ID ascending. The mock knows only this query.
# Eleven digits: the template asks for the last ID plus one, and IDs have up to ten.
_FROM_ID: Final = re.compile(r"id:\[([1-9][0-9]{0,10}) TO \*\]")
_MAX_PER_PAGE: Final = 100
# The mock keeps IDs as integer: beyond that there are no tickets.
_MAX_ID: Final = 2_147_483_647


@router.get("/tickets/search")
async def search_tickets(  # noqa: PLR0917
    sessions: SessionsDep,
    query: str,
    sort_by: Literal["id"],
    order_by: Literal["asc"],
    per_page: Annotated[int, Query(ge=1, le=_MAX_PER_PAGE)] = 50,
    page: Annotated[int, Query(ge=1)] = 1,
    expand: bool = False,
) -> list[TicketOut]:
    """Declared before /tickets/{ticket_id}, which would otherwise take "search" as an ID."""
    del sort_by, order_by, expand  # only the one order; tickets always come expanded
    match = _FROM_ID.fullmatch(query)
    if match is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="unsupported query")
    if int(match.group(1)) > _MAX_ID:
        return []
    async with sessions.begin() as session:
        rows = await session.scalars(
            select(ZammadTicket)
            .where(ZammadTicket.id >= int(match.group(1)))
            .order_by(ZammadTicket.id)
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
        return [TicketOut.model_validate(row) for row in rows]


@router.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: int, sessions: SessionsDep) -> TicketOut:
    async with sessions.begin() as session:
        return TicketOut.model_validate(await _ticket(session, ticket_id))


@router.get("/ticket_articles/by_ticket/{ticket_id}")
async def articles(ticket_id: int, sessions: SessionsDep) -> list[ArticleOut]:
    async with sessions.begin() as session:
        await _ticket(session, ticket_id)
        rows = await session.scalars(
            select(ZammadArticle)
            .where(ZammadArticle.ticket_id == ticket_id)
            .order_by(ZammadArticle.id)
        )
        return [ArticleOut.model_validate(row) for row in rows]


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
async def create_ticket(data: TicketIn, sessions: SessionsDep) -> TicketOut:
    async with sessions.begin() as session:
        ticket_id = found(await session.scalar(select(zammad_ticket_seq.next_value())), "id")
        ticket = ZammadTicket(
            id=ticket_id,
            number=str(31000 + ticket_id),
            title=data.title,
            group=data.group,
            state="new",
            priority=data.priority,
            owner_id=1,
        )
        session.add(ticket)
        if data.article is not None and data.article.body:
            article_id = await session.scalar(select(zammad_article_seq.next_value()))
            session.add(
                ZammadArticle(
                    id=article_id,
                    ticket_id=ticket_id,
                    body=data.article.body,
                    internal=data.article.internal,
                    sender="Customer",
                    created_by_id=_AGENT_USER,
                )
            )
        await session.flush()
        return TicketOut.model_validate(ticket)


@router.post("/ticket_articles", status_code=status.HTTP_201_CREATED)
async def create_article(data: NewArticle, sessions: SessionsDep) -> ArticleOut:
    async with sessions.begin() as session:
        ticket = await _ticket(session, data.ticket_id)
        article_id = await session.scalar(select(zammad_article_seq.next_value()))
        article = ZammadArticle(
            id=article_id,
            ticket_id=ticket.id,
            body=data.body,
            internal=data.internal,
            sender="Agent",
            created_by_id=_AGENT_USER,
        )
        session.add(article)
        ticket.updated_at = utc_now()
        await session.flush()
        return ArticleOut.model_validate(article)


@router.put("/tickets/{ticket_id}")
async def update_ticket(ticket_id: int, data: TicketUpdate, sessions: SessionsDep) -> TicketOut:
    async with sessions.begin() as session:
        ticket = await _ticket(session, ticket_id)
        changes = data.model_dump(exclude_none=True)
        if not changes:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="nothing to change")
        for field, value in changes.items():
            setattr(ticket, field, value)
        ticket.updated_at = utc_now()
        await session.flush()
        return TicketOut.model_validate(ticket)
