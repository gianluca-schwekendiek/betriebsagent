"""Append-only case history. Other modules use it via app.audit.interface only."""

import uuid
from collections.abc import Collection
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import ColumnElement, and_, case, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import CaseEvent
from app.core.db import Database

Actor = Literal["user", "agent", "system"]

_COST_STEP: Final = Decimal("0.000001")
# Outcomes of an approved action that need a person (overview of the dashboard).
_EXECUTION_PROBLEMS: Final = ("execution.blocked", "execution.not_executed", "execution.unknown")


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


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelCosts:
    """Successful model calls since the start of the day (UTC), summed without content.

    Calls without a cost estimate are counted by their tokens; calls without input tokens are
    counted on their own, because their costs cannot be estimated at all.
    """

    priced_usd: Decimal
    unpriced_input_tokens: int
    unpriced_output_tokens: int
    unmeasured_calls: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelUsage:
    """The calls of one model in a period, for the tile "Modelle im Einsatz" (11.12.2026).

    `cost_usd` sums the priced calls; `unpriced_calls` had tokens but no price. `failed_calls`
    ended with an error code. Durations are the median and the 95th percentile of all calls.
    """

    model: str
    calls: int
    failed_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    unpriced_calls: int
    median_ms: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseCost:
    """The priced model costs of one case in a period, and its calls without a price."""

    case_id: uuid.UUID
    cost_usd: Decimal
    unpriced_calls: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DayCount:
    """What happened on one day (UTC) in the given areas, for the charts of the dashboard.

    `costs_usd` sums the priced model calls of all areas; calls without a price are left out.
    """

    day: date
    cases_created: int = 0
    cases_completed: int = 0
    approved: int = 0
    rejected: int = 0
    lapsed: int = 0
    errors: int = 0
    costs_usd: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True, kw_only=True)
class ProblemCount:
    """How often a step failed with one code: failed calls and actions without a clear result."""

    kind: str
    code: str | None
    count: int


class AuditService:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def model_costs_today(self, free_models: Collection[str] = ()) -> ModelCosts:
        """Costs of all model calls of the current day (UTC, database clock), in all cases.

        `free_models` are left out, for example the scripted test model, which costs nothing.
        """
        unpriced = CaseEvent.cost_usd.is_(None)
        unmeasured = and_(unpriced, CaseEvent.input_tokens.is_(None))
        day_start = func.timezone(
            literal_column("'UTC'"),
            func.date_trunc("day", func.timezone(literal_column("'UTC'"), func.clock_timestamp())),
        )
        query = select(
            func.coalesce(func.sum(CaseEvent.cost_usd), 0),
            func.coalesce(func.sum(case((unpriced, CaseEvent.input_tokens), else_=0)), 0),
            func.coalesce(func.sum(case((unpriced, CaseEvent.output_tokens), else_=0)), 0),
            func.count().filter(unmeasured),
        ).where(
            CaseEvent.kind == "model.called",
            CaseEvent.code == "ok",
            CaseEvent.created_at >= day_start,
        )
        if free_models:
            query = query.where(or_(CaseEvent.model.is_(None), CaseEvent.model.not_in(free_models)))
        async with self._db.transaction() as s:
            priced, unpriced_in, unpriced_out, calls = (await s.execute(query)).one()
        return ModelCosts(
            priced_usd=Decimal(priced),
            unpriced_input_tokens=int(unpriced_in),
            unpriced_output_tokens=int(unpriced_out),
            unmeasured_calls=int(calls),
        )

    @staticmethod
    def _since_days(days: int) -> ColumnElement[datetime]:
        """The start of the period: today (UTC, database clock) and the `days - 1` days before."""
        utc: ColumnElement[str] = literal_column("'UTC'")
        today = func.date_trunc("day", func.timezone(utc, func.now()))
        return func.timezone(utc, today - timedelta(days=days - 1))

    async def model_usage(self, days: int, free_models: Collection[str] = ()) -> list[ModelUsage]:
        """Calls per model in the period, in all areas (management only), most expensive first.

        A call of a model in `free_models` never counts as one without a price: it costs nothing.
        """
        calls = CaseEvent.kind == "model.called"
        ok = CaseEvent.code == "ok"
        unpriced = and_(
            ok,
            CaseEvent.cost_usd.is_(None),
            CaseEvent.input_tokens.is_not(None),
            CaseEvent.model.not_in(tuple(free_models) or ("",)),
        )
        query = (
            select(
                CaseEvent.model,
                func.count(),
                func.count().filter(or_(CaseEvent.code.is_(None), CaseEvent.code != "ok")),
                func.coalesce(func.sum(CaseEvent.input_tokens), 0),
                func.coalesce(func.sum(CaseEvent.output_tokens), 0),
                func.coalesce(func.sum(CaseEvent.cost_usd).filter(ok), 0),
                func.count().filter(unpriced),
                func.percentile_cont(0.5).within_group(CaseEvent.duration_ms),
            )
            .where(
                calls, CaseEvent.model.is_not(None), CaseEvent.created_at >= self._since_days(days)
            )
            .group_by(CaseEvent.model)
        )
        async with self._db.transaction() as s:
            rows = (await s.execute(query)).all()
        result = [
            ModelUsage(
                model=str(model),
                calls=int(count),
                failed_calls=int(failed),
                input_tokens=int(tokens_in),
                output_tokens=int(tokens_out),
                cost_usd=Decimal(cost),
                unpriced_calls=int(unknown),
                median_ms=None if median is None else round(float(median)),
            )
            for model, count, failed, tokens_in, tokens_out, cost, unknown, median in rows
        ]
        return sorted(result, key=lambda usage: (-usage.cost_usd, -usage.calls, usage.model))

    async def case_costs(self, days: int, free_models: Collection[str] = ()) -> list[CaseCost]:
        """The priced model costs per case in the period, in all areas (management only).

        Calls of a model in `free_models` cost nothing and are no calls without a price.
        """
        ok = and_(CaseEvent.kind == "model.called", CaseEvent.code == "ok")
        paid = or_(CaseEvent.model.is_(None), CaseEvent.model.not_in(tuple(free_models) or ("",)))
        query = (
            select(
                CaseEvent.case_id,
                func.coalesce(func.sum(CaseEvent.cost_usd), 0),
                func.count().filter(and_(CaseEvent.cost_usd.is_(None), paid)),
            )
            .where(ok, CaseEvent.created_at >= self._since_days(days))
            .group_by(CaseEvent.case_id)
        )
        async with self._db.transaction() as s:
            rows = (await s.execute(query)).all()
        return [
            # The sum is never NULL thanks to coalesce; the typing of SQLAlchemy cannot know.
            CaseCost(case_id=case_id, cost_usd=Decimal(cost or 0), unpriced_calls=int(unknown))
            for case_id, cost, unknown in rows
        ]

    async def daily_counts(
        self, areas: Collection[str], days: int, free_models: Collection[str] = ()
    ) -> list[DayCount]:
        """The last `days` days up to today (UTC, database clock), oldest first, every day listed.

        Only counts and sums, never content (decision 0051). The errors are the same as in
        `problems_since`.
        """
        utc: ColumnElement[str] = literal_column("'UTC'")
        today = func.date_trunc("day", func.timezone(utc, func.now()))
        start = func.timezone(utc, today - timedelta(days=days - 1))
        day = func.date(func.timezone(utc, CaseEvent.created_at))
        decided = CaseEvent.kind == "approval.decided"
        failed_call = and_(
            CaseEvent.kind.like("%.called"),
            CaseEvent.code.is_not(None),
            CaseEvent.code.not_in(("ok", "not_found")),
        )
        counts = (
            select(
                day,
                func.count().filter(CaseEvent.kind == "case.created"),
                func.count().filter(CaseEvent.kind == "case.completed"),
                func.count().filter(and_(decided, CaseEvent.code != "rejected")),
                func.count().filter(and_(decided, CaseEvent.code == "rejected")),
                func.count().filter(CaseEvent.kind.in_(("approval.expired", "approval.cancelled"))),
                func.count().filter(or_(failed_call, CaseEvent.kind.in_(_EXECUTION_PROBLEMS))),
            )
            .where(CaseEvent.area.in_(areas), CaseEvent.created_at >= start)
            .group_by(day)
        )
        costs = (
            select(day, func.coalesce(func.sum(CaseEvent.cost_usd), 0))
            .where(
                CaseEvent.kind == "model.called",
                CaseEvent.code == "ok",
                CaseEvent.created_at >= start,
            )
            .group_by(day)
        )
        if free_models:
            costs = costs.where(or_(CaseEvent.model.is_(None), CaseEvent.model.not_in(free_models)))
        async with self._db.transaction() as s:
            first: date = (await s.execute(select(func.date(start)))).scalar_one()
            rows = {row[0]: row[1:] for row in await s.execute(counts)}
            sums = {row[0]: Decimal(row[1]) for row in await s.execute(costs)}
        result: list[DayCount] = []
        for offset in range(days):
            current = first + timedelta(days=offset)
            created, completed, approved, rejected, lapsed, errors = rows.get(current, (0,) * 6)
            result.append(
                DayCount(
                    day=current,
                    cases_created=int(created),
                    cases_completed=int(completed),
                    approved=int(approved),
                    rejected=int(rejected),
                    lapsed=int(lapsed),
                    errors=int(errors),
                    costs_usd=sums.get(current, Decimal("0")),
                )
            )
        return result

    async def problems_since(self, areas: Collection[str], hours: int) -> list[ProblemCount]:
        """Failed model and tool calls and unclear actions of the last hours, in the given areas."""
        # A missing object is an answer, not a failure, as for the pipelines.
        failed_call = and_(
            CaseEvent.kind.like("%.called"),
            CaseEvent.code.is_not(None),
            CaseEvent.code.not_in(("ok", "not_found")),
        )
        count = func.count()
        query = (
            select(CaseEvent.kind, CaseEvent.code, count)
            .where(
                CaseEvent.area.in_(areas),
                CaseEvent.created_at >= func.now() - timedelta(hours=hours),
                or_(failed_call, CaseEvent.kind.in_(_EXECUTION_PROBLEMS)),
            )
            .group_by(CaseEvent.kind, CaseEvent.code)
            .order_by(count.desc(), CaseEvent.kind, CaseEvent.code)
        )
        async with self._db.transaction() as s:
            rows = await s.execute(query)
            return [ProblemCount(kind=kind, code=code, count=int(n)) for kind, code, n in rows]

    async def recent_event_numbers(self, areas: Collection[str], seconds: int) -> frozenset[int]:
        """Sequence numbers of the events of the last seconds in the given areas (live data).

        A window instead of "after number n": numbers are taken at insert and can become visible
        out of order, so a cursor could skip an event that commits late.
        """
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(CaseEvent.seq).where(
                    CaseEvent.area.in_(areas),
                    CaseEvent.created_at >= func.now() - timedelta(seconds=seconds),
                )
            )
            return frozenset(rows)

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
