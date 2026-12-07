"""Conversations: messages start triage cases, replies follow their state, only the owner sees."""

import uuid
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.agent.interface import AgentResult, ChatTurn
from app.channels import service as service_module
from app.channels.interface import (
    AI_NOTICE,
    AccountNotActiveError,
    ConversationBusyError,
    ConversationInfo,
    ConversationNotFoundError,
    ConversationRecords,
    ConversationService,
    InvalidMessageError,
    MessageConflictError,
)
from app.core.db import Database
from app.core.settings import Settings
from tests.integration.world import World

pytestmark = pytest.mark.anyio

ANSWER = AgentResult(outcome="answer", code="ok", model="fake", text="Testantwort")


@asynccontextmanager
async def _keep(_user_id: uuid.UUID) -> AsyncIterator[None]:
    yield


class Chat:
    """A world with a conversation service for one person."""

    def __init__(self, world: World, settings: Settings) -> None:
        self.world = world
        self.settings = settings
        self.owner = uuid.uuid4()
        self.service = ConversationService(
            world.database,
            settings,
            world.runtime.cases,
            world.approvals,
            wake=world.runtime.wake,
            keep_account=_keep,
        )

    async def start(self, message: str = "Hallo") -> ConversationInfo:
        return await self.service.start(owner_id=self.owner, request_id=uuid.uuid4(), text=message)

    async def post(self, conversation: ConversationInfo, message: str) -> ConversationInfo:
        return await self.service.post(
            owner_id=self.owner,
            conversation_id=conversation.id,
            request_id=uuid.uuid4(),
            text=message,
        )

    async def settle(self, conversation: ConversationInfo) -> ConversationInfo:
        """Run the agent and write its reply, as the background loops would."""
        await self.world.step()
        await self.service.follow_once()
        return await self.service.get(self.owner, conversation.id)


@pytest.fixture
async def chat(database: Database, migrated: Settings) -> AsyncIterator[Chat]:
    world = World(database, migrated)
    await world.launch()
    yield Chat(world, migrated)
    await world.engine.shutdown()


def _kinds(conversation: ConversationInfo) -> list[tuple[str, str]]:
    return [(message.role, message.kind) for message in conversation.messages]


async def test_a_conversation_starts_with_the_ai_notice(chat: Chat) -> None:
    chat.world.model.result = ANSWER
    started = await chat.start("Wie lange dauert eine Lieferung?")
    assert started.busy
    assert _kinds(started) == [("agent", "notice"), ("user", "request")]
    assert started.messages[0].text == AI_NOTICE
    done = await chat.settle(started)
    assert not done.busy
    assert done.messages[-1].text == "Testantwort"
    assert chat.world.model.tasks == ["triage"]
    assert chat.world.model.histories == [()]


async def test_the_next_message_sees_the_conversation(chat: Chat) -> None:
    chat.world.model.result = ANSWER
    first = await chat.settle(await chat.start("Bitte setze mein Ticket auf erledigt."))
    second = await chat.settle(await chat.post(first, "T-5001"))
    assert chat.world.model.histories[-1] == (
        ChatTurn(role="user", text="Bitte setze mein Ticket auf erledigt."),
        ChatTurn(role="agent", text="Testantwort"),
    )
    assert _kinds(second)[-2:] == [("user", "request"), ("agent", "answer")]


async def test_the_chosen_model_stays_with_the_conversation(chat: Chat) -> None:
    """Decision 0054: the choice goes to the case of each message until the person changes it;
    the reply names the model that wrote it."""
    chat.world.model.result = ANSWER
    started = await chat.service.start(
        owner_id=chat.owner, request_id=uuid.uuid4(), text="Hallo", model="eu.chosen"
    )
    assert started.model == "eu.chosen"
    first = await chat.settle(started)
    reply = first.messages[-1]
    assert (reply.kind, reply.model) == ("answer", "fake")
    assert [m.model for m in first.messages if m.role == "user" or m.kind == "notice"] == [
        None,
        None,
    ]
    changed = await chat.service.post(
        owner_id=chat.owner,
        conversation_id=first.id,
        request_id=uuid.uuid4(),
        text="Noch etwas",
        model=None,
    )
    assert changed.model is None
    await chat.settle(changed)
    assert chat.world.model.models == ["eu.chosen", None]


async def test_a_new_message_waits_for_the_reply(chat: Chat) -> None:
    started = await chat.start()
    with pytest.raises(ConversationBusyError):
        await chat.post(started, "Noch etwas")


async def test_the_same_request_adds_one_message(chat: Chat) -> None:
    request_id = uuid.uuid4()
    first = await chat.service.start(owner_id=chat.owner, request_id=request_id, text="Hallo")
    again = await chat.service.start(owner_id=chat.owner, request_id=request_id, text="Hallo")
    assert (again.id, len(again.messages)) == (first.id, 2)
    with pytest.raises(MessageConflictError):
        await chat.service.start(owner_id=chat.owner, request_id=request_id, text="Anders")


@pytest.mark.parametrize("message", ["", "   ", "x" * 10_001, "null \x00 byte"])
async def test_invalid_messages_are_refused(chat: Chat, message: str) -> None:
    with pytest.raises(InvalidMessageError):
        await chat.start(message)


async def test_only_the_owner_sees_the_conversation(chat: Chat) -> None:
    started = await chat.start()
    with pytest.raises(ConversationNotFoundError):
        await chat.service.get(uuid.uuid4(), started.id)
    with pytest.raises(ConversationNotFoundError):
        await chat.service.post(
            owner_id=uuid.uuid4(), conversation_id=started.id, request_id=uuid.uuid4(), text="x"
        )
    assert await chat.service.list_for(uuid.uuid4()) == []
    assert [c.id for c in await chat.service.list_for(chat.owner)] == [started.id]


async def test_a_proposal_is_followed_until_it_is_executed(chat: Chat) -> None:
    proposed = await chat.settle(await chat.start("Der Drucker druckt nicht."))
    reply = proposed.messages[-1]
    assert reply.kind == "proposal"
    assert reply.approval_id is not None
    assert "Mein Vorschlag: ein neues Ticket" in reply.text
    assert not proposed.busy
    (case,) = await chat.world.runtime.cases.list_cases(["support"])
    await chat.world.decide(case)
    await chat.world.step()
    done = await chat.settle(proposed)
    assert done.messages[-1].kind == "result"
    assert done.messages[-1].text.startswith("Erledigt: ein neues Ticket")
    assert "(Ticket T-1)" in done.messages[-1].text
    # A further round writes nothing: the message is settled.
    assert await chat.service.follow_once() == 0


async def test_the_list_shows_work_of_the_ai_and_open_approvals(
    chat: Chat, database: Database
) -> None:
    started = await chat.start("Der Drucker druckt nicht.")
    (summary,) = await chat.service.list_for(chat.owner)
    assert (summary.busy, summary.waiting_approval) == (True, False)
    proposed = await chat.settle(started)
    (summary,) = await chat.service.list_for(chat.owner)
    assert (summary.busy, summary.waiting_approval) == (False, True)
    assert proposed.waiting_approval
    # An approval past its time no longer waits for anybody, even before the cleanup marks it.
    async with database.transaction() as session:
        await session.execute(
            text("UPDATE approvals.approvals SET expires_at = now() - interval '1 minute'")
        )
    (summary,) = await chat.service.list_for(chat.owner)
    assert not summary.waiting_approval


async def test_a_decided_approval_no_longer_waits(chat: Chat) -> None:
    await chat.settle(await chat.start("Der Drucker druckt nicht."))
    (case,) = await chat.world.runtime.cases.list_cases(["support"])
    await chat.world.decide(case, "reject")
    (summary,) = await chat.service.list_for(chat.owner)
    assert not summary.waiting_approval


async def test_a_rejection_hands_over(chat: Chat) -> None:
    proposed = await chat.settle(await chat.start("Der Drucker druckt nicht."))
    (case,) = await chat.world.runtime.cases.list_cases(["support"])
    await chat.world.decide(case, "reject")
    done = await chat.settle(proposed)
    assert done.messages[-1].kind == "handover"
    assert "abgelehnt" in done.messages[-1].text


async def test_the_agent_names_its_reason_for_a_hand_over(chat: Chat) -> None:
    chat.world.model.result = AgentResult(
        outcome="needs_human", code="agent_handover", model="fake", text="Keine Quelle."
    )
    done = await chat.settle(await chat.start("Gibt es dazu eine Regel?"))
    assert done.messages[-1].text.endswith("Begründung der KI: Keine Quelle.")


async def test_a_lost_case_is_created_again(chat: Chat) -> None:
    started = await chat.start()
    await chat.world.sql("UPDATE channels.messages SET case_id = NULL WHERE role = 'user'")
    chat.world.model.result = ANSWER
    await chat.service.follow_once()
    done = await chat.settle(started)
    assert done.messages[-1].kind == "answer"
    assert len(await chat.world.runtime.cases.list_cases(["support"])) == 1


async def test_the_history_is_limited(database: Database, migrated: Settings) -> None:
    world = World(database, migrated)
    await world.launch()
    try:
        limited = Chat(world, migrated.model_copy(update={"chat_history_messages": 2}))
        world.model.result = ANSWER
        conversation = await limited.settle(await limited.start("eins"))
        conversation = await limited.settle(await limited.post(conversation, "zwei"))
        await limited.settle(await limited.post(conversation, "drei"))
        assert [turn.text for turn in world.model.histories[-1]] == ["zwei", "Testantwort"]
    finally:
        await world.engine.shutdown()


async def test_export_and_deletion_cover_conversations(chat: Chat, database: Database) -> None:
    chat.world.model.result = ANSWER
    await chat.settle(await chat.start("Persönliche Frage"))
    records = ConversationRecords(database)
    (exported,) = await records.export_by_owner(chat.owner)
    messages = exported["messages"]
    assert isinstance(messages, list)
    assert [m["text"] for m in messages][1:] == ["Persönliche Frage", "Testantwort"]
    assert await records.delete_inactive(timedelta(days=1)) == 0
    assert await records.delete_by_owner(chat.owner) == 1
    async with database.transaction() as session:
        left = await session.scalar(text("SELECT count(*) FROM channels.messages"))
    assert left == 0
    assert await records.export_by_owner(chat.owner) == []


async def test_inactive_conversations_are_deleted(chat: Chat, database: Database) -> None:
    await chat.start()
    await chat.world.sql(
        "UPDATE channels.conversations SET updated_at = clock_timestamp() - interval '3 days'"
    )
    assert await ConversationRecords(database).delete_inactive(timedelta(days=2)) == 1


async def test_all_open_messages_are_followed_page_by_page(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Messages that wait for a decision never keep newer ones from being answered."""
    monkeypatch.setattr(service_module, "_FOLLOW_LIMIT", 1)
    waiting = await chat.settle(await chat.start("Der Drucker druckt nicht."))
    assert waiting.messages[-1].kind == "proposal"
    chat.world.model.result = ANSWER
    other = Chat(chat.world, chat.settings)
    answered = await other.settle(await other.start("Frage?"))
    assert answered.messages[-1].kind == "answer"


async def test_no_history_with_zero_messages(database: Database, migrated: Settings) -> None:
    world = World(database, migrated)
    await world.launch()
    try:
        none = Chat(world, migrated.model_copy(update={"chat_history_messages": 0}))
        world.model.result = ANSWER
        conversation = await none.settle(await none.start("eins"))
        await none.settle(await none.post(conversation, "zwei"))
        assert world.model.histories[-1] == ()
    finally:
        await world.engine.shutdown()


async def test_a_second_message_of_a_new_thread_finds_the_conversation(chat: Chat) -> None:
    first = await chat.service.start(
        owner_id=chat.owner, request_id=uuid.uuid4(), text="eins", external_ref="slack:T:D:1"
    )
    with pytest.raises(ConversationBusyError):
        await chat.service.start(
            owner_id=chat.owner, request_id=uuid.uuid4(), text="zwei", external_ref="slack:T:D:1"
        )
    with pytest.raises(ConversationNotFoundError):
        await chat.service.start(
            owner_id=uuid.uuid4(), request_id=uuid.uuid4(), text="drei", external_ref="slack:T:D:1"
        )
    assert [c.id for c in await chat.service.list_for(chat.owner)] == [first.id]


class _Gone(AbstractAsyncContextManager[None]):
    """The account of the person no longer exists."""

    async def __aenter__(self) -> None:
        raise AccountNotActiveError

    async def __aexit__(self, *_: object) -> None:
        return None


def _gone(_user_id: uuid.UUID) -> _Gone:
    return _Gone()


async def test_nothing_is_stored_for_an_inactive_account(chat: Chat) -> None:
    started = await chat.start()
    gone = ConversationService(
        chat.world.database,
        chat.settings,
        chat.world.runtime.cases,
        chat.world.approvals,
        wake=chat.world.runtime.wake,
        keep_account=_gone,
    )
    with pytest.raises(AccountNotActiveError):
        await gone.start(owner_id=uuid.uuid4(), request_id=uuid.uuid4(), text="Hallo")
    with pytest.raises(AccountNotActiveError):
        await gone.post(
            owner_id=chat.owner, conversation_id=started.id, request_id=uuid.uuid4(), text="x"
        )
    # A message whose case is missing settles with a notice instead of being retried forever.
    await chat.world.sql("UPDATE channels.messages SET case_id = NULL WHERE role = 'user'")
    await gone.follow_once()
    done = await chat.service.get(chat.owner, started.id)
    assert done.messages[-1].kind == "error"
    assert not done.busy
