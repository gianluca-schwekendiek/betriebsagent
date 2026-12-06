"""Slack without Slack: Bolt gets the requests like in Socket Mode, a local server is the Web API.

This is how Bolt tests itself: `async_dispatch` with a request and a client whose base URL points
to a fake server. The rest is real: database, conversations, approvals and the workflow runtime.
"""

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from slack_bolt.async_app import AsyncApp
from slack_bolt.request.async_request import AsyncBoltRequest
from slack_sdk.web.async_client import AsyncWebClient

from app.agent.interface import AgentResult
from app.auth.interface import AuthService
from app.channels.interface import ConversationService, SlackLinks
from app.channels.slack import APPROVE, CHANGE, CHANGE_VIEW, REJECT, SlackChannel
from app.core.db import Database
from app.core.settings import Settings
from tests.integration.world import World

pytestmark = pytest.mark.anyio

TEAM, CHANNEL, SLACK_USER, OTHER_USER = "T1", "D1", "U1", "U2"
PASSWORD = "ein-langes-test-passwort"
ANSWER = AgentResult(outcome="answer", code="ok", model="fake", text="Antwort <!channel> & mehr")


@asynccontextmanager
async def _keep(_user_id: uuid.UUID) -> AsyncIterator[None]:
    yield


class FakeSlack:
    """Answers the Web API like Slack and records every call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._ts = 0
        # Answers for the next calls of chat.postMessage: HTTP status and Slack error code.
        self.failures: list[tuple[int, str]] = []

    async def handle(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        if request.content_type == "application/json":
            data: dict[str, Any] = await request.json()
        else:
            data = {key: str(value) for key, value in (await request.post()).items()}
        self.calls.append((method, data))
        if method == "auth.test":
            return web.json_response(
                {"ok": True, "user_id": "UBOT", "bot_id": "BBOT", "team_id": TEAM, "user": "bot"}
            )
        if method == "chat.postMessage" and self.failures:
            status, error = self.failures.pop(0)
            headers = {"Retry-After": "1"} if status == 429 else {}
            return web.json_response({"ok": False, "error": error}, status=status, headers=headers)
        self._ts += 1
        return web.json_response({"ok": True, "ts": f"1700000001.{self._ts:06d}"})

    def of(self, method: str) -> list[dict[str, Any]]:
        return [data for name, data in self.calls if name == method]


class Slack:
    """The Slack channel of one world, with a linked person."""

    def __init__(
        self, world: World, settings: Settings, auth: AuthService, client: AsyncWebClient
    ) -> None:
        self.world = world
        self.auth = auth
        self.links = SlackLinks(world.database)

        self.conversations = ConversationService(
            world.database,
            settings,
            world.runtime.cases,
            world.approvals,
            wake=world.runtime.wake,
            keep_account=_keep,
        )
        self.app = AsyncApp(client=client, process_before_response=True)
        self.channel = SlackChannel(
            self.app,
            settings,
            conversations=self.conversations,
            links=self.links,
            auth=auth,
            approvals=world.approvals,
            wake=world.runtime.wake,
        )
        self.user_id: uuid.UUID | None = None

    async def person(
        self, roles: tuple[str, ...] = ("employee",), areas: tuple[str, ...] = ("support",)
    ) -> uuid.UUID:
        email = f"{uuid.uuid4().hex}@beispiel.test"
        return await self.auth.create_user(email, "Slack-Testperson", PASSWORD, roles, areas)

    async def link(self, user_id: uuid.UUID, slack_user: str = SLACK_USER) -> None:
        code = await self.links.new_code(user_id)
        assert await self.links.redeem(code.code, TEAM, slack_user) == user_id

    async def dispatch(self, body: dict[str, Any]) -> tuple[int, str]:
        response = await self.app.async_dispatch(AsyncBoltRequest(body=body, mode="socket_mode"))
        return response.status, response.body

    async def message(
        self, text: str, ts: str, thread_ts: str | None = None, user: str = SLACK_USER
    ) -> None:
        event: dict[str, Any] = {
            "type": "message",
            "channel_type": "im",
            "channel": CHANNEL,
            "user": user,
            "text": text,
            "ts": ts,
            "team": TEAM,
        }
        if thread_ts is not None:
            event["thread_ts"] = thread_ts
        body = {
            "type": "event_callback",
            "team_id": TEAM,
            "api_app_id": "A1",
            "event": event,
            "event_id": f"Ev{ts}",
            "event_time": 1,
        }
        status, _ = await self.dispatch(body)
        assert status == 200

    async def replies(self) -> None:
        """Run the agent, write the replies and send them to Slack."""
        await self.world.step()
        await self.conversations.follow_once()
        await self.channel.deliver_once()

    async def click(
        self, action_id: str, value: str, user: str = SLACK_USER, blocks: list[Any] | None = None
    ) -> None:
        body = {
            "type": "block_actions",
            "team": {"id": TEAM},
            "user": {"id": user, "team_id": TEAM},
            "api_app_id": "A1",
            "trigger_id": "trigger-1",
            "container": {
                "type": "message",
                "message_ts": "1700000001.000009",
                "channel_id": CHANNEL,
            },
            "channel": {"id": CHANNEL},
            "message": {"ts": "1700000001.000009", "blocks": blocks or []},
            "actions": [
                {
                    "type": "button",
                    "action_id": action_id,
                    "block_id": "decision",
                    "value": value,
                    "action_ts": "1",
                }
            ],
        }
        status, _ = await self.dispatch(body)
        assert status == 200

    async def submit(self, metadata: str, values: dict[str, Any], user: str = SLACK_USER) -> str:
        body = {
            "type": "view_submission",
            "team": {"id": TEAM},
            "user": {"id": user, "team_id": TEAM},
            "api_app_id": "A1",
            "trigger_id": "trigger-2",
            "view": {
                "id": "V1",
                "type": "modal",
                "callback_id": CHANGE_VIEW,
                "private_metadata": metadata,
                "state": {"values": values},
            },
        }
        _, response = await self.dispatch(body)
        return response


@pytest.fixture
async def fake() -> AsyncIterator[tuple[FakeSlack, AsyncWebClient]]:
    slack = FakeSlack()
    server_app = web.Application()
    server_app.router.add_post("/api/{method}", slack.handle)
    server = TestServer(server_app)
    await server.start_server()
    client = AsyncWebClient(token="xoxb-test", base_url=str(server.make_url("/api/")))
    yield slack, client
    await server.close()


@pytest.fixture
async def slack(
    database: Database,
    migrated: Settings,
    service: AuthService,
    fake: tuple[FakeSlack, AsyncWebClient],
) -> AsyncIterator[Slack]:
    world = World(database, migrated)
    await world.launch()
    yield Slack(world, migrated, service, fake[1])
    await world.engine.shutdown()


def _posted_texts(fake: FakeSlack) -> list[str]:
    return [str(data.get("text")) for data in fake.of("chat.postMessage")]


def _button_value(fake: FakeSlack) -> str:
    for data in fake.of("chat.postMessage"):
        blocks = data.get("blocks")
        blocks = json.loads(blocks) if isinstance(blocks, str) else blocks or []
        for block in blocks:
            if block.get("type") == "actions":
                return str(block["elements"][0]["value"])
    raise AssertionError("no buttons")


# ----- people and links ---------------------------------------------------------------


async def test_an_unlinked_account_gets_the_notice_and_how_to_link(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    await slack.message("Hallo", ts="1.1")
    (text,) = _posted_texts(fake[0])
    assert "Hier antwortet eine KI" in text
    assert "verbinden" in text
    assert await slack.conversations.list_for(uuid.uuid4()) == []
    assert slack.world.model.requests == []


async def test_a_code_from_the_web_ui_links_the_account_once(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    user_id = await slack.person()
    code = await slack.links.new_code(user_id)
    await slack.message(f"verbinden {code.code.lower()}", ts="2.1")
    assert await slack.links.user_for(TEAM, SLACK_USER) == user_id
    await slack.message(f"verbinden {code.code}", ts="2.2", user=OTHER_USER)
    assert await slack.links.user_for(TEAM, OTHER_USER) is None
    first, second = _posted_texts(fake[0])
    assert "verknüpft" in first
    assert "ungültig" in second


async def test_a_person_without_the_role_cannot_chat(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    await slack.link(await slack.person(("accounting",), ("finance",)))
    await slack.message("Hallo", ts="3.1")
    assert "nicht chatten" in _posted_texts(fake[0])[0]
    assert slack.world.model.requests == []


# ----- conversations -------------------------------------------------------------------


async def test_a_question_is_answered_in_its_thread_as_plain_text(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    user_id = await slack.person()
    await slack.link(user_id)
    slack.world.model.result = ANSWER
    await slack.message("Frage?", ts="4.1")
    await slack.message("Frage?", ts="4.1")  # Slack sends an event again
    await slack.replies()
    notice, answer = fake[0].of("chat.postMessage")
    assert notice["thread_ts"] == answer["thread_ts"] == "4.1"
    assert "Hier antwortet eine KI" in notice["text"]
    # No mention, no link: the text is escaped, the blocks are plain text.
    assert answer["text"] == "Antwort &lt;!channel&gt; &amp; mehr"
    blocks = (
        answer["blocks"] if isinstance(answer["blocks"], list) else json.loads(answer["blocks"])
    )
    assert {block["text"]["type"] for block in blocks if block["type"] == "section"} == {
        "plain_text"
    }
    (summary,) = await slack.conversations.list_for(user_id)
    assert summary.channel == "slack"
    assert len(slack.world.model.requests) == 1
    # Sent once: a further round sends nothing.
    assert await slack.channel.deliver_once() == 0


async def test_a_reply_in_the_thread_continues_the_conversation(slack: Slack) -> None:
    await slack.link(await slack.person())
    slack.world.model.result = ANSWER
    await slack.message("Bitte setze mein Ticket auf erledigt.", ts="5.1")
    await slack.replies()
    await slack.message("T-5009", ts="5.2", thread_ts="5.1")
    await slack.replies()
    assert [turn.text for turn in slack.world.model.histories[-1]] == [
        "Bitte setze mein Ticket auf erledigt.",
        "Antwort <!channel> & mehr",
    ]


async def test_a_new_message_waits_for_the_reply(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    await slack.link(await slack.person())
    await slack.message("Erste Nachricht", ts="6.1")
    await slack.message("Noch etwas", ts="6.2", thread_ts="6.1")
    assert "arbeite noch" in _posted_texts(fake[0])[-1]


# ----- decisions ----------------------------------------------------------------------


async def _proposal(slack: Slack, fake: FakeSlack) -> str:
    await slack.link(await slack.person())
    await slack.message("Der Drucker druckt nicht.", ts="7.1")
    await slack.replies()
    return _button_value(fake)


async def _status(slack: Slack) -> str:
    (case,) = await slack.world.runtime.cases.list_cases(["support"])
    return (await slack.world.approval(case)).status


async def test_approve_by_button(slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]) -> None:
    value = await _proposal(slack, fake[0])
    blocks = [
        {"type": "actions", "elements": []},
        {"type": "section", "text": {"type": "plain_text", "text": "x"}},
    ]
    await slack.click(APPROVE, value, blocks=blocks)
    assert await _status(slack) == "approved"
    (update,) = fake[0].of("chat.update")
    updated = (
        update["blocks"] if isinstance(update["blocks"], list) else json.loads(update["blocks"])
    )
    assert [block["type"] for block in updated] == ["section", "context"]
    assert "Freigegeben von Slack-Testperson" in update["text"]


async def test_a_link_button_is_only_acknowledged(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    # Slack opens the knowledge page itself; the click must be acknowledged, nothing else.
    await slack.click("open_source_0", "")
    assert [name for name, _ in fake[0].calls if name.startswith(("chat.", "views."))] == []


async def test_reject_by_button(slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]) -> None:
    await slack.click(REJECT, await _proposal(slack, fake[0]))
    assert await _status(slack) == "rejected"


async def test_an_unlinked_click_decides_nothing(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    await slack.click(APPROVE, await _proposal(slack, fake[0]), user=OTHER_USER)
    assert await _status(slack) == "pending"
    (ephemeral,) = fake[0].of("chat.postEphemeral")
    assert "Keine Berechtigung" in ephemeral["text"]


async def test_an_outdated_button_decides_nothing(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    value = json.loads(await _proposal(slack, fake[0]))
    await slack.click(APPROVE, json.dumps(value | {"f": "0" * 64}))
    assert await _status(slack) == "pending"
    assert "geändert" in fake[0].of("chat.postEphemeral")[0]["text"]


async def test_change_by_dialog(slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]) -> None:
    value = await _proposal(slack, fake[0])
    await slack.click(CHANGE, value)
    (opened,) = fake[0].of("views.open")
    view = opened["view"] if isinstance(opened["view"], dict) else json.loads(opened["view"])
    assert view["callback_id"] == CHANGE_VIEW
    inputs = [block["block_id"] for block in view["blocks"] if block["type"] == "input"]
    assert inputs == ["subject", "description", "category", "urgency", "contact_id"]

    def values(subject: str) -> dict[str, Any]:
        text = {"type": "plain_text_input"}
        return {
            "subject": {"value": text | {"value": subject}},
            "description": {"value": text | {"value": "Neu"}},
            "category": {"value": text | {"value": "general"}},
            "urgency": {"value": {"type": "static_select", "selected_option": {"value": "low"}}},
            "contact_id": {"value": text | {"value": None}},
        }

    invalid = await slack.submit(view["private_metadata"], values("zwei\nZeilen"))
    assert json.loads(invalid)["response_action"] == "errors"
    assert await _status(slack) == "pending"
    assert await slack.submit(view["private_metadata"], values("Neuer Betreff")) == ""
    (case,) = await slack.world.runtime.cases.list_cases(["support"])
    approval = await slack.world.approval(case)
    assert approval.status == "approved"
    assert approval.approved_args is not None
    assert (approval.approved_args["subject"], approval.approved_args["urgency"]) == (
        "Neuer Betreff",
        "low",
    )


async def test_a_rate_limit_pauses_the_delivery_without_losing_replies(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    await slack.link(await slack.person())
    slack.world.model.result = ANSWER
    await slack.message("Frage?", ts="8.1")
    await slack.world.step()
    await slack.conversations.follow_once()
    fake[0].failures = [(429, "ratelimited")]
    assert await slack.channel.deliver_once() == 0
    assert len(await slack.conversations.undelivered("slack")) == 2
    # Still paused: nothing is sent.
    assert await slack.channel.deliver_once() == 0
    slack.channel._paused_until = 0.0
    assert await slack.channel.deliver_once() == 2
    assert await slack.conversations.undelivered("slack") == []


async def test_a_refused_reply_is_given_up(
    slack: Slack, fake: tuple[FakeSlack, AsyncWebClient]
) -> None:
    await slack.link(await slack.person())
    await slack.message("Hallo", ts="9.1")
    await slack.world.step()
    await slack.conversations.follow_once()
    fake[0].failures = [(200, "channel_not_found")]
    assert await slack.channel.deliver_once() == 1
    assert await slack.conversations.undelivered("slack") == []
