"""Calls over sipgate Flow (decision 0038), from the first event to the end, against Postgres."""

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text

from app.agent.interface import AgentAccess, AgentResult, ProposedAction, SourceRef
from app.audit.interface import AuditService
from app.auth.service import AuthService
from app.channels.interface import HMAC_KEY, ConversationRecords
from app.channels.phone import (
    AFTER_CONSENT,
    CALL_LIMIT,
    CONSENT_AGAIN,
    GOODBYE,
    HOLD_LINES,
    NO_CONSENT,
    NO_TRANSFER,
    QUESTION_LIMIT,
    SILENCE,
    STILL_WORKING,
    TOO_LONG,
    TRANSFER,
    TRANSFER_FAILED,
    PhoneCalls,
    announcement,
    caller_hmac,
    phone_conversations,
)
from app.channels.speech import ANSWERED
from app.core.db import Database
from app.core.settings import Settings
from app.privacy.interface import PrivacyService
from tests.integration.world import World

pytestmark = pytest.mark.anyio

KEY = b"phone-test-key"
CALLER = "4915112345678"
TRANSFER_TO = "4930999999"
SOURCE = SourceRef(
    label="Q1", source="files", external_id="lieferung", title="Lieferbedingungen", heading="Dauer"
)
ANSWER = AgentResult(
    outcome="answer",
    code="ok",
    model="fake",
    text="Die Lieferung dauert drei Tage [Q1].",
    sources=(SOURCE,),
)
HANDOVER = AgentResult(outcome="needs_human", code="agent_handover", model="fake", text="Mensch")
PROPOSAL = AgentResult(
    outcome="proposal",
    code="ok",
    model="fake",
    proposal=ProposedAction(
        action="create_ticket",
        args={
            "subject": "Beschädigte Lieferung",
            "description": "Der Karton war eingedrückt.",
            "category": "delivery",
            "urgency": "normal",
            "contact_id": None,
        },
        reason="Der Anrufer meldet einen Schaden.",
    ),
)


class Line:
    """One call: sends the events sipgate would send. While the webhook waits, the agent runs
    (`agent_runs`), or not, to simulate a slow answer."""

    def __init__(
        self,
        world: World,
        settings: Settings,
        *,
        agent_runs: bool = True,
        key: bytes = KEY,
        caller: str = CALLER,
    ) -> None:
        self.world = world
        self.caller = caller
        self.key = key
        self.settings = settings
        self.agent_runs = agent_runs
        self.session_id = str(uuid.uuid4())
        self.now = 0.0
        self.conversations = phone_conversations(
            world.database,
            settings,
            world.runtime.cases,
            world.approvals,
            wake=world.runtime.wake,
        )
        self.calls = self._calls()

    def _calls(self) -> PhoneCalls:
        return PhoneCalls(
            self.world.database,
            self.settings,
            self.conversations,
            self.key,
            sleep=self._sleep,
            clock=lambda: self.now,
        )

    async def _sleep(self, seconds: float) -> None:
        self.now += seconds
        if self.agent_runs:
            await self.world.step()

    def restart(self) -> None:
        """A new process: nothing in memory survives."""
        self.calls = self._calls()

    async def send(self, kind: str, **fields: Any) -> list[dict[str, Any]] | None:
        session = {"id": self.session_id, "account_id": "test", "phone_number": "4921100000"}
        if kind in {"session_start", "user_input_timeout"}:
            session |= {"direction": "inbound", "from_phone_number": self.caller}
        return await self.calls.handle({"type": kind, "session": session, **fields})

    async def say(self, sentence: str) -> list[dict[str, Any]] | None:
        return await self.send("user_speak", text=sentence)

    async def agree(self) -> None:
        await self.send("session_start")
        assert _spoken(await self.say("Ja")) == [AFTER_CONSENT]

    async def row(self) -> dict[str, Any]:
        async with self.world.database.transaction() as s:
            row = (
                await s.execute(
                    text("SELECT * FROM channels.phone_calls WHERE session_id = :sid"),
                    {"sid": self.session_id},
                )
            ).one()
            return dict(row._mapping)


def _spoken(actions: list[dict[str, Any]] | None) -> list[str]:
    return [action["text"] for action in actions or () if action["type"] == "speak"]


def _types(actions: list[dict[str, Any]] | None) -> list[str]:
    return [action["type"] for action in actions or ()]


def _with_transfer(settings: Settings, **values: Any) -> Settings:
    return settings.model_copy(
        update={
            "phone_transfer_number": TRANSFER_TO,
            "phone_caller_id_name": "Hotline",
            "phone_caller_id_number": "4921100000",
        }
        | values
    )


@pytest.fixture
async def world(database: Database, migrated: Settings) -> AsyncIterator[World]:
    world = World(database, migrated)
    await world.launch()
    yield world
    await world.engine.shutdown()


@pytest.fixture
def line(world: World, migrated: Settings) -> Line:
    return Line(world, _with_transfer(migrated))


async def _count(world: World, sql: str, **values: Any) -> int:
    async with world.database.transaction() as s:
        return int((await s.execute(text(sql), values)).scalar_one())


# ----- announcement and consent -------------------------------------------------------------


async def test_the_announcement_comes_first_and_cannot_be_interrupted(line: Line) -> None:
    actions = await line.send("session_start")
    assert actions is not None
    configure, speak = actions
    assert configure == {
        "type": "configure_transcription",
        "session_id": line.session_id,
        "provider": "SIPGATE_QWEN",
        "languages": ["de-DE"],
    }
    assert speak["text"] == announcement(line.settings)
    assert speak["barge_in"] == {"strategy": "none"}
    assert speak["tts"] == {"provider": "kugelaudio", "voice": "963", "language": "de"}
    assert speak["user_input_timeout_seconds"] > 0
    row = await line.row()
    # Before the consent: the state, nothing else.
    assert (row["state"], row["owner_id"], row["caller_hmac"]) == ("consent", None, None)


async def test_a_whole_call_answers_from_public_knowledge_and_stores_no_number(
    line: Line,
) -> None:
    line.world.model.result = ANSWER
    await line.agree()
    actions = await line.say("Wie lange dauert die Lieferung?")
    assert _spoken(actions) == ["Die Lieferung dauert drei Tage. Quelle: Lieferbedingungen."]
    assert actions is not None
    assert actions[0]["barge_in"] == {"strategy": "minimum_characters"}
    assert line.world.model.tasks == ["phone"]
    assert line.world.model.accesses == [AgentAccess(external=True)]
    row = await line.row()
    assert row["state"] == "talking"
    assert row["caller_hmac"] == caller_hmac(KEY, CALLER)
    # The transcript: the announcement, the question and exactly what was spoken.
    async with line.world.database.transaction() as s:
        messages = (
            await s.execute(
                text(
                    "SELECT m.role, m.kind, m.text, m.delivered_at IS NOT NULL AS delivered"
                    " FROM channels.messages m JOIN channels.conversations c"
                    " ON c.id = m.conversation_id WHERE c.id = :cid ORDER BY m.seq"
                ),
                {"cid": row["conversation_id"]},
            )
        ).all()
    assert [tuple(m) for m in messages] == [
        ("agent", "notice", announcement(line.settings), True),
        ("user", "request", "Wie lange dauert die Lieferung?", False),
        ("agent", "answer", "Die Lieferung dauert drei Tage. Quelle: Lieferbedingungen.", True),
    ]
    # The number is nowhere in plain text: every row of these tables, as text.
    for query in (
        "SELECT count(*) FROM channels.phone_calls t WHERE t::text LIKE :n",
        "SELECT count(*) FROM channels.conversations t WHERE t::text LIKE :n",
        "SELECT count(*) FROM channels.messages t WHERE t::text LIKE :n",
        "SELECT count(*) FROM workflows.cases t WHERE t::text LIKE :n",
        "SELECT count(*) FROM audit.case_events t WHERE t::text LIKE :n",
    ):
        assert await _count(line.world, query, n=f"%{CALLER}%") == 0, query
    assert (
        await _count(
            line.world, "SELECT count(*) FROM channels.phone_calls t WHERE t::text LIKE :n", n="%"
        )
        == 1
    )


async def test_without_consent_nothing_is_stored_and_a_person_takes_over(line: Line) -> None:
    await line.send("session_start")
    actions = await line.say("Nein")
    assert _spoken(actions) == [f"{NO_CONSENT} {TRANSFER}"]
    assert actions is not None
    assert actions[0]["barge_in"] == {"strategy": "none"}
    transfer = await line.send("assistant_speech_ended")
    assert transfer == [
        {
            "type": "transfer",
            "session_id": line.session_id,
            "target_phone_number": TRANSFER_TO,
            "caller_id_name": "Hotline",
            "caller_id_number": "4921100000",
            "timeout": 30,
        }
    ]
    assert await line.send("session_end") is None
    row = await line.row()
    assert (row["state"], row["outcome"]) == ("ended", "transferred")
    assert (row["owner_id"], row["caller_hmac"], row["conversation_id"]) == (None, None, None)
    assert line.world.model.tasks == []
    assert await _count(line.world, "SELECT count(*) FROM channels.conversations") == 0


async def test_an_unclear_answer_is_asked_once_more(line: Line) -> None:
    await line.send("session_start")
    assert _spoken(await line.say("Wie bitte?")) == [CONSENT_AGAIN]
    assert _spoken(await line.send("dtmf_received", digit="1")) == [AFTER_CONSENT]


async def test_a_second_unclear_answer_or_silence_counts_as_no(line: Line) -> None:
    await line.send("session_start")
    assert _spoken(await line.send("user_input_timeout")) == [CONSENT_AGAIN]
    assert _spoken(await line.send("dtmf_received", digit="9")) == [f"{NO_CONSENT} {TRANSFER}"]
    assert (await line.row())["outcome"] == "no_consent"


async def test_without_a_transfer_number_the_call_ends_politely(
    world: World, migrated: Settings
) -> None:
    line = Line(world, migrated)
    await line.send("session_start")
    assert _spoken(await line.send("dtmf_received", digit="2")) == [f"{NO_CONSENT} {NO_TRANSFER}"]
    assert await line.send("assistant_speech_ended") == [
        {"type": "hangup", "session_id": line.session_id}
    ]


# ----- answers, handover, proposals ---------------------------------------------------------


async def test_the_agent_hands_over_and_the_caller_is_put_through(line: Line) -> None:
    line.world.model.result = HANDOVER
    await line.agree()
    assert _spoken(await line.say("Ich möchte einen Menschen sprechen")) == [TRANSFER]
    assert _types(await line.send("assistant_speech_ended")) == ["transfer"]


async def test_a_concern_becomes_a_ticket_proposal_that_support_decides(line: Line) -> None:
    line.world.model.result = PROPOSAL
    await line.agree()
    assert _spoken(await line.say("Meine Lieferung ist beschädigt angekommen")) == [ANSWERED]
    assert (await line.row())["state"] == "talking"
    (case_id,) = [
        row[0]
        for row in await _rows(line.world, "SELECT id FROM workflows.cases WHERE task = 'phone'")
    ]
    case = await line.world.runtime.cases.get(case_id, ["support"])
    approval = await line.world.approval(case)
    assert approval.proposed_args["contact_id"] is None
    assert approval.proposed_args["description"] == (
        f"Der Karton war eingedrückt.\n\nEingang: Telefon · Vorgang {case_id}"
    )
    await line.world.decide(case)
    await line.world.step()
    assert (await line.world.case(case)).status == "completed"
    assert len(line.world.writer.writes) == 1
    # The caller is gone by now; the transcript notes the result.
    await line.conversations.follow_once()
    (result,) = await _rows(line.world, "SELECT text FROM channels.messages WHERE kind = 'result'")
    assert result[0] == "Erledigt: Ihr Anliegen ist als Ticket T-1 angelegt."


async def _rows(world: World, sql: str) -> list[Any]:
    async with world.database.transaction() as s:
        return list((await s.execute(text(sql))).all())


async def test_a_slow_answer_gets_hold_lines_then_a_person(
    world: World, migrated: Settings
) -> None:
    line = Line(world, _with_transfer(migrated), agent_runs=False)
    world.model.result = ANSWER
    await line.agree()
    assert _spoken(await line.say("Wie lange dauert die Lieferung?")) == [HOLD_LINES[0]]
    assert _spoken(await line.send("assistant_speech_ended")) == [HOLD_LINES[1]]
    assert _spoken(await line.say("Hallo?")) == [STILL_WORKING]
    assert _spoken(await line.send("assistant_speech_ended")) == [f"{TOO_LONG} {TRANSFER}"]
    assert _types(await line.send("assistant_speech_ended")) == ["transfer"]
    row = await line.row()
    assert (row["state"], row["outcome"]) == ("transferring", "hold_limit")


async def test_an_answer_that_arrives_during_a_hold_line_is_spoken_next(
    world: World, migrated: Settings
) -> None:
    line = Line(world, _with_transfer(migrated), agent_runs=False)
    world.model.result = ANSWER
    await line.agree()
    assert _spoken(await line.say("Wie lange dauert die Lieferung?")) == [HOLD_LINES[0]]
    line.agent_runs = True
    assert _spoken(await line.send("assistant_speech_ended")) == [
        "Die Lieferung dauert drei Tage. Quelle: Lieferbedingungen."
    ]
    # Spoken once: the end of the answer brings nothing new.
    assert await line.send("assistant_speech_ended") is None


async def test_a_failed_transfer_ends_with_an_apology(line: Line) -> None:
    line.world.model.result = HANDOVER
    await line.agree()
    await line.say("Einen Menschen bitte")
    await line.send("assistant_speech_ended")
    back = await line.send("session_start", transfer_failed_reason="busy")
    assert _spoken(back) == [TRANSFER_FAILED]
    assert await line.send("assistant_speech_ended") == [
        {"type": "hangup", "session_id": line.session_id}
    ]
    await line.send("session_end")
    assert (await line.row())["outcome"] == "transfer_failed"


async def test_silence_is_asked_about_once_then_the_call_ends(line: Line) -> None:
    await line.agree()
    assert _spoken(await line.send("user_input_timeout")) == [SILENCE]
    assert _spoken(await line.send("user_input_timeout")) == [GOODBYE]
    assert _types(await line.send("assistant_speech_ended")) == ["hangup"]


async def test_the_number_of_questions_is_limited(world: World, migrated: Settings) -> None:
    line = Line(world, _with_transfer(migrated, phone_questions_max=1))
    world.model.result = ANSWER
    await line.agree()
    await line.say("Wie lange dauert die Lieferung?")
    assert _spoken(await line.say("Und der Versand?")) == [f"{QUESTION_LIMIT} {TRANSFER}"]


async def test_a_number_over_the_daily_limit_gets_a_person_without_the_assistant(
    world: World, migrated: Settings
) -> None:
    """Decision 0064: greeting and AI notice, then the transfer; no consent asked, nothing
    stored, no model run. Another number is not affected."""
    settings = _with_transfer(migrated, phone_calls_per_number_day=1)
    number = f"4917{uuid.uuid4().int % 10**9:09d}"
    await Line(world, settings, caller=number).agree()
    second = Line(world, settings, caller=number)
    spoken = _spoken(await second.send("session_start"))
    assert len(spoken) == 1
    assert spoken[0].startswith("Guten Tag")
    assert "KI-Assistenten" in spoken[0]
    assert spoken[0].endswith(f"{CALL_LIMIT} {TRANSFER}")
    row = await second.row()
    assert (row["outcome"], row["caller_hmac"], row["owner_id"]) == ("call_limit", None, None)
    assert _types(await second.send("assistant_speech_ended")) == ["transfer"]
    other = Line(world, settings, caller=f"4917{uuid.uuid4().int % 10**9:09d}")
    await other.agree()


async def test_the_next_question_sees_the_conversation(line: Line) -> None:
    line.world.model.result = ANSWER
    await line.agree()
    await line.say("Wie lange dauert die Lieferung?")
    await line.say("Und nach Österreich?")
    history = line.world.model.histories[-1]
    assert [turn.role for turn in history] == ["user", "agent"]
    assert history[0].text == "Wie lange dauert die Lieferung?"


# ----- robustness ---------------------------------------------------------------------------


async def test_a_restart_of_api_keeps_the_call(line: Line) -> None:
    line.world.model.result = ANSWER
    await line.agree()
    line.restart()
    assert _spoken(await line.say("Wie lange dauert die Lieferung?")) == [
        "Die Lieferung dauert drei Tage. Quelle: Lieferbedingungen."
    ]


async def test_a_repeated_start_does_not_reset_the_call(line: Line) -> None:
    await line.agree()
    assert await line.send("session_start") is None
    assert (await line.row())["state"] == "talking"


async def test_events_of_unknown_calls_change_nothing(line: Line) -> None:
    assert await line.say("Ja") is None
    assert await line.send("assistant_speech_ended") is None
    assert await line.send("session_end") is None
    assert await _count(line.world, "SELECT count(*) FROM channels.phone_calls") == 0


async def test_the_chat_does_not_follow_phone_conversations(line: Line) -> None:
    """The chat service would answer with chat texts; only the phone service answers calls."""
    chat_service = type(line.conversations)(
        line.world.database,
        line.settings,
        line.world.runtime.cases,
        line.world.approvals,
        wake=line.world.runtime.wake,
        keep_account=_no_account,
    )
    line.agent_runs = False
    line.world.model.result = ANSWER
    await line.agree()
    await line.say("Wie lange dauert die Lieferung?")
    await line.world.step()
    assert await chat_service.follow_once() == 0
    assert await line.conversations.follow_once() == 1


def _no_account(_owner: uuid.UUID) -> contextlib.AbstractAsyncContextManager[None]:
    return contextlib.nullcontext()


# ----- export, erasure and retention per number ---------------------------------------------


def _privacy(world: World) -> PrivacyService:
    return PrivacyService(
        world.database,
        AuthService(world.database, world.settings),
        AuditService(world.database),
        world.approvals,
    )


async def test_a_caller_is_exported_and_erased_by_number(line: Line) -> None:
    line.world.model.result = PROPOSAL
    await line.agree()
    await line.say("Meine Lieferung ist beschädigt angekommen")
    privacy = _privacy(line.world)
    # The number in another notation finds the same calls.
    found = caller_hmac(KEY, "+49 151 12345678")
    assert found is not None
    exported = await privacy.export_caller(found)
    data: dict[str, Any] = json.loads(json.dumps(exported, default=str))
    (call,) = data["calls"]
    assert call["call"]["session_id"] == line.session_id
    (conversation,) = call["conversations"]
    texts = [message["text"] for message in conversation["messages"]]
    assert "Meine Lieferung ist beschädigt angekommen" in texts
    assert call["approvals"][0]["action"] == "create_ticket"
    assert CALLER not in json.dumps(data)

    (job,) = await privacy.request_caller_erasure(found)
    await privacy.process_erasures(line.world.runtime.delete_case)
    done = await privacy.get_job(job.id)
    assert done is not None
    assert done.status == "done"
    for query in (
        "SELECT count(*) FROM channels.phone_calls",
        "SELECT count(*) FROM channels.conversations",
        "SELECT count(*) FROM channels.messages",
        "SELECT count(*) FROM workflows.cases",
        "SELECT count(*) FROM approvals.approvals",
    ):
        assert await _count(line.world, query) == 0, query
    assert await privacy.export_caller(found) is None


async def test_calls_follow_the_retention_period(world: World, migrated: Settings) -> None:
    answered = Line(world, _with_transfer(migrated))
    world.model.result = ANSWER
    await answered.agree()
    await answered.say("Wie lange dauert die Lieferung?")
    refused = Line(world, _with_transfer(migrated))
    await refused.send("session_start")
    await refused.say("Nein")
    assert await _count(world, "SELECT count(*) FROM channels.phone_calls") == 2
    await ConversationRecords(world.database).delete_inactive(timedelta(days=1))
    assert await _count(world, "SELECT count(*) FROM channels.phone_calls") == 2
    await ConversationRecords(world.database).delete_inactive(timedelta(0))
    assert await _count(world, "SELECT count(*) FROM channels.phone_calls") == 0
    assert await _count(world, "SELECT count(*) FROM channels.conversations") == 0


def _cli(settings: Settings, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "app.privacy.cli", *args],
        env={**os.environ, "DB_NAME": settings.db_name, "APP_ENV": "test"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


async def test_the_command_line_finds_a_caller_by_number(world: World, migrated: Settings) -> None:
    key = migrated.read_secret(HMAC_KEY).get_secret_value().encode()
    line = Line(world, _with_transfer(migrated), key=key)
    await line.agree()

    async def run(*args: str) -> tuple[int, str]:
        result = await asyncio.to_thread(_cli, migrated, *args)
        return result.returncode, result.stdout

    code, output = await run("export-person", "--phone", "+49 151 12345678")
    assert code == 0
    assert json.loads(output)["calls"][0]["call"]["session_id"] == line.session_id
    assert CALLER not in output
    assert (await run("export-person", "--phone", "+49 30 0000000"))[0] == 1
    assert (await run("export-person", "--phone", "keine Nummer"))[0] == 2
    assert (await run("export-person", "--phone", CALLER, "--email", "a@beispiel.test"))[0] == 2
    assert (await run("delete-person", "--phone", CALLER))[0] == 2
    # Without the API, nothing is deleted and no success is reported.
    code, output = await run("delete-person", "--phone", CALLER, "--yes", "--wait-seconds", "1")
    assert code == 1
    assert "not finished yet" in output
    assert await _count(world, "SELECT count(*) FROM channels.phone_calls") == 1


async def test_a_later_result_of_an_earlier_question_is_not_spoken(line: Line) -> None:
    line.world.model.result = PROPOSAL
    await line.agree()
    assert _spoken(await line.say("Meine Lieferung ist beschädigt angekommen")) == [ANSWERED]
    (case_id,) = [
        row[0]
        for row in await _rows(line.world, "SELECT id FROM workflows.cases WHERE task = 'phone'")
    ]
    case = await line.world.runtime.cases.get(case_id, ["support"])
    await line.world.decide(case, "reject")
    await line.world.step()
    # The phone loop notes the decision in the transcript while the caller is still on the line.
    assert await line.conversations.follow_once() == 1
    line.world.model.result = ANSWER
    assert _spoken(await line.say("Wie lange dauert die Lieferung?")) == [
        "Die Lieferung dauert drei Tage. Quelle: Lieferbedingungen."
    ]
    assert (await line.row())["state"] == "talking"


async def test_a_call_stays_findable_while_its_conversation_lasts(line: Line) -> None:
    line.world.model.result = ANSWER
    await line.agree()
    await line.say("Wie lange dauert die Lieferung?")
    # The call started long ago, but its conversation had a message recently.
    await line.world.sql("UPDATE channels.phone_calls SET created_at = now() - interval '40 days'")
    records = ConversationRecords(line.world.database)
    await records.delete_inactive(timedelta(days=30))
    assert await _count(line.world, "SELECT count(*) FROM channels.phone_calls") == 1
    await line.world.sql(
        "UPDATE channels.conversations SET updated_at = now() - interval '40 days'"
    )
    await records.delete_inactive(timedelta(days=30))
    assert await _count(line.world, "SELECT count(*) FROM channels.phone_calls") == 0
    assert await _count(line.world, "SELECT count(*) FROM channels.conversations") == 0
