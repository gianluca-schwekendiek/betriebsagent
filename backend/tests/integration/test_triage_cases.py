"""Triage cases: task, history, assignment ids, hand-over text and the costs of the day."""

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.agent.interface import AgentResult, ChatTurn, ProposedAction
from app.approvals.interface import Decider
from app.audit.interface import AuditService, NewEvent, append_event
from app.core.db import Database
from app.core.settings import Settings
from app.workflows.interface import CaseConflictError
from tests.integration.world import World

pytestmark = pytest.mark.anyio

HISTORY = (
    ChatTurn(role="user", text="Bitte setze mein Ticket auf erledigt."),
    ChatTurn(role="agent", text="Um welche Ticketnummer geht es?"),
)
DECIDER = Decider(user_id=uuid.uuid4(), roles=frozenset({"employee"}), areas=frozenset({"support"}))


@pytest.fixture
async def world(database: Database, migrated: Settings) -> AsyncIterator[World]:
    world = World(database, migrated)
    await world.launch()
    yield world
    await world.engine.shutdown()


async def _triage(world: World, request: str = "T-5001") -> uuid.UUID:
    info = await world.runtime.cases.create(
        user_id=uuid.uuid4(),
        request_id=uuid.uuid4(),
        area="support",
        text=request,
        task="triage",
        history=HISTORY,
    )
    return info.id


def _proposal(action: str, **args: str) -> AgentResult:
    proposal = ProposedAction(action=action, args=args, reason="unchecked")
    return AgentResult(outcome="proposal", code="ok", model="fake", proposal=proposal)


async def test_the_run_gets_task_and_history(world: World) -> None:
    case_id = await _triage(world)
    await world.step()
    assert world.model.tasks == ["triage"]
    assert world.model.histories == [HISTORY]
    assert world.model.requests == ["T-5001"]
    info = await world.runtime.cases.get(case_id, ["support"])
    assert (info.task, info.history) == ("triage", HISTORY)


async def test_test_requests_stay_support_without_history(world: World) -> None:
    await world.proposed()
    assert world.model.tasks == ["support"]
    assert world.model.histories == [()]


async def test_the_same_request_with_another_task_is_a_conflict(world: World) -> None:
    user_id, request_id = uuid.uuid4(), uuid.uuid4()
    cases = world.runtime.cases
    await cases.create(user_id=user_id, request_id=request_id, area="support", text="x")
    with pytest.raises(CaseConflictError):
        await cases.create(
            user_id=user_id, request_id=request_id, area="support", text="x", task="triage"
        )


async def test_the_assignee_id_comes_from_the_configured_list(world: World) -> None:
    world.model.result = _proposal("assign_ticket", ticket_id="T-5001", assignee_name="support-2")
    case_id = await _triage(world)
    await world.step()
    (approval,) = await world.approvals.list_for_case(case_id, DECIDER)
    assert approval.proposed_args == {
        "ticket_id": "T-5001",
        "assignee_name": "support-2",
        "assignee_id": "support-2",
    }


async def test_an_unknown_person_is_no_proposal(world: World) -> None:
    world.model.result = _proposal("assign_ticket", ticket_id="T-5001", assignee_name="Chef")
    case_id = await _triage(world)
    await world.step()
    info = await world.runtime.cases.get(case_id, ["support"])
    assert (info.status, info.code) == ("needs_human", "invalid_proposal")
    assert await world.approvals.list_for_case(case_id, DECIDER) == []


async def test_the_reason_of_a_hand_over_is_kept(world: World) -> None:
    world.model.result = AgentResult(
        outcome="needs_human", code="agent_handover", model="fake", text="Keine Quelle gefunden."
    )
    case_id = await _triage(world, "Gibt es dazu eine Regel?")
    await world.step()
    info = await world.runtime.cases.get(case_id, ["support"])
    assert (info.status, info.code) == ("needs_human", "agent_handover")
    assert info.answer_text == "Keine Quelle gefunden."


async def test_deletion_erases_the_history(world: World) -> None:
    case_id = await _triage(world)
    await world.step()
    assert await world.runtime.cases.start_deletion(case_id, "test")
    async with world.database.transaction() as session:
        query = text("SELECT history FROM workflows.cases WHERE id = :id")
        assert list((await session.execute(query, {"id": case_id})).scalars()) == [None]


# ----- costs of the day ---------------------------------------------------------------


async def _model_event(
    database: Database,
    *,
    code: str = "ok",
    model: str = "m",
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost_usd: Decimal | None = None,
) -> None:
    event = NewEvent(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        area="support",
        kind="model.called",
        actor="agent",
        code=code,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost_usd,
    )
    async with database.transaction() as session:
        await append_event(session, event)


async def test_costs_of_the_day_count_only_successful_paid_calls(database: Database) -> None:
    audit = AuditService(database)
    before = await audit.model_costs_today(("scripted",))
    await _model_event(database, input_tokens=10, output_tokens=5, cost_usd=Decimal("0.25"))
    await _model_event(database, input_tokens=1_000, output_tokens=200)
    # A call without price and without tokens cannot be estimated at all.
    await _model_event(database)
    await _model_event(database, code="model_rate_limit")
    await _model_event(database, model="scripted")
    after = await audit.model_costs_today(("scripted",))
    assert after.priced_usd - before.priced_usd == Decimal("0.25")
    assert after.unpriced_input_tokens - before.unpriced_input_tokens == 1_000
    assert after.unpriced_output_tokens - before.unpriced_output_tokens == 200
    assert after.unmeasured_calls - before.unmeasured_calls == 1
