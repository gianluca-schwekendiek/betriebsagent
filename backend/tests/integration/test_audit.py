"""Case history: append-only, without content, written together with the change it describes.

Rows are never removed, not even in tests: every test uses its own case ID.
"""

import uuid
from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.audit.interface import (
    AuditService,
    EventConflictError,
    NewEvent,
    append_event,
    event_id,
)
from app.core.db import Database

pytestmark = pytest.mark.anyio


def _event(case_id: uuid.UUID, key: str = "created") -> NewEvent:
    return NewEvent(
        id=event_id(case_id, key),
        case_id=case_id,
        area="support",
        kind="case.created",
        actor="system",
    )


async def _append(database: Database, *events: NewEvent) -> None:
    async with database.transaction() as session:
        for event in events:
            await append_event(session, event)


async def test_events_keep_their_order_and_values(database: Database) -> None:
    case_id, user_id = uuid.uuid4(), uuid.uuid4()
    by_user = replace(_event(case_id, "user"), actor="user", actor_user_id=user_id)
    model_call = replace(
        _event(case_id, "model"),
        kind="model.responded",
        actor="agent",
        model="eu.anthropic.claude-haiku-5-5",
        duration_ms=1200,
        input_tokens=900,
        output_tokens=80,
        cost_usd=Decimal("0.0001434999"),
    )
    await _append(database, _event(case_id), by_user, model_call)

    audit = AuditService(database)
    events = await audit.list_events(case_id, ["support"])
    assert [event.id for event in events] == [
        event_id(case_id, key) for key in ("created", "user", "model")
    ]
    assert events[2].cost_usd == Decimal("0.000143")
    assert events[0].cost_usd is None
    assert [e.id for e in await audit.list_events_of_person(user_id, [])] == [by_user.id]


async def test_history_is_filtered_by_area(database: Database) -> None:
    case_id = uuid.uuid4()
    await _append(database, _event(case_id))
    audit = AuditService(database)
    assert await audit.list_events(case_id, ["finance"]) == []
    assert await audit.list_events(case_id, []) == []
    assert len(await audit.list_events(case_id, ["finance", "support"])) == 1


async def test_repeating_an_event_has_no_effect_but_changing_it_fails(database: Database) -> None:
    case_id = uuid.uuid4()
    event = replace(_event(case_id), cost_usd=Decimal("0.00000049"))
    await _append(database, event)
    await _append(database, event, event)
    with pytest.raises(EventConflictError):
        await _append(database, replace(event, code="other"))
    assert len(await AuditService(database).list_events(case_id, ["support"])) == 1


async def test_event_is_rolled_back_with_the_change(database: Database) -> None:
    case_id = uuid.uuid4()

    async def failing_change() -> None:
        async with database.transaction() as session:
            await append_event(session, _event(case_id))
            msg = "change failed"
            raise RuntimeError(msg)

    with pytest.raises(RuntimeError, match="change failed"):
        await failing_change()
    assert await AuditService(database).list_events(case_id, ["support"]) == []


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit.case_events SET code = 'changed' WHERE case_id = :case_id",
        "DELETE FROM audit.case_events WHERE case_id = :case_id",
        "TRUNCATE audit.case_events",
        "TRUNCATE audit.case_events CASCADE",
    ],
)
async def test_direct_sql_cannot_change_events(
    database: Database, owner_database: Database, statement: str
) -> None:
    """Even the table's owner, who may do anything else, is stopped by the trigger; the API's
    role is already refused the right (test_database_roles.py)."""
    case_id = uuid.uuid4()
    await _append(database, _event(case_id))
    parameters = {"case_id": case_id} if ":case_id" in statement else {}
    with pytest.raises(DBAPIError, match="append-only"):
        async with owner_database.transaction() as session:
            await session.execute(text(statement), parameters)
    (event,) = await AuditService(database).list_events(case_id, ["support"])
    assert event.code is None


@pytest.mark.parametrize(
    "changes",
    [
        {"code": "Max Mustermann"},
        {"code": "max@beispiel.test"},
        {"kind": "free text"},
        {"tool": "get ticket"},
        {"model": "a model with text"},
        {"area": "Support Nord"},
        {"actor": "user"},
        {"actor_user_id": uuid.UUID(int=1)},
        {"actor": "somebody"},
    ],
    ids=str,
)
async def test_free_text_and_wrong_actors_are_rejected(
    database: Database, changes: dict[str, object]
) -> None:
    case_id = uuid.uuid4()
    with pytest.raises(IntegrityError):
        await _append(database, replace(_event(case_id), **changes))  # type: ignore[arg-type]
    assert await AuditService(database).list_events(case_id, ["support"]) == []
