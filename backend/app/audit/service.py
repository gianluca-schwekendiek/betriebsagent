"""Append-only case history. Other modules use it via app.audit.interface only."""

import uuid
from collections.abc import Collection
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import CaseEvent
from app.core.db import Database

Actor = Literal["user", "agent", "system"]

_COST_STEP: Final = Decimal("0.000001")


class EventConflictError(Exception):
    """An event with this ID already exists with different data."""


@dataclass(frozen=True, slots=True, kw_only=True)
class NewEvent:
    """An event without content: only IDs, short technical codes and measurements."""

    id: uuid.UUID
    case_id: uuid.UUID
    area: str
    kind: str
    actor: Actor
    actor_user_id: uuid.UUID | None = None
    approval_id: uuid.UUID | None = None
    code: str | None = None
    tool: str | None = None
    model: str | None = None
    duration_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordedEvent(NewEvent):
    seq: int
    created_at: datetime


def event_id(case_id: uuid.UUID, key: str) -> uuid.UUID:
    """Stable ID for an event that may be written again after a crash."""
    return uuid.uuid5(case_id, key)


async def append_event(session: AsyncSession, event: NewEvent) -> bool:
    """Add an event in the caller's transaction, so it commits together with the change.

    Writing the same event again has no effect and returns False. The same ID with different data
    is an error.
    """
    if event.cost_usd is not None:
        event = replace(event, cost_usd=event.cost_usd.quantize(_COST_STEP))
    values = asdict(event)
    inserted = await session.scalar(
        insert(CaseEvent)
        .values(**values)
        .on_conflict_do_nothing(index_elements=[CaseEvent.id])
        .returning(CaseEvent.id)
    )
    if inserted is not None:
        return True
    existing = await session.scalar(select(CaseEvent).where(CaseEvent.id == event.id))
    if existing is None or any(getattr(existing, key) != value for key, value in values.items()):
        raise EventConflictError(str(event.id))
    return False


def _recorded(row: CaseEvent) -> RecordedEvent:
    actor: Actor = "system"
    if row.actor == "user":
        actor = "user"
    elif row.actor == "agent":
        actor = "agent"
    return RecordedEvent(
        seq=row.seq,
        id=row.id,
        case_id=row.case_id,
        area=row.area,
        kind=row.kind,
        actor=actor,
        actor_user_id=row.actor_user_id,
        approval_id=row.approval_id,
        code=row.code,
        tool=row.tool,
        model=row.model,
        duration_ms=row.duration_ms,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost_usd=row.cost_usd,
        created_at=row.created_at,
    )


class AuditService:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def list_events(self, case_id: uuid.UUID, areas: Collection[str]) -> list[RecordedEvent]:
        """The whole history of a case, if it belongs to one of the given areas."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(CaseEvent)
                .where(CaseEvent.case_id == case_id, CaseEvent.area.in_(areas))
                .order_by(CaseEvent.seq)
            )
            return [_recorded(row) for row in rows]

    async def list_events_of_person(
        self, user_id: uuid.UUID, case_ids: Collection[uuid.UUID]
    ) -> list[RecordedEvent]:
        """The whole history of the given cases and everything the user did in other cases."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(CaseEvent)
                .where(or_(CaseEvent.actor_user_id == user_id, CaseEvent.case_id.in_(case_ids)))
                .order_by(CaseEvent.seq)
            )
            return [_recorded(row) for row in rows]
