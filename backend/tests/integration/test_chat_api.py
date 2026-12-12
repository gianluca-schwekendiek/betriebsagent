"""Web chat and Slack link through the HTTP API: roles, owners and the content of chat cases."""

import re
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx2
import pyotp
import pytest

from app.agent.interface import AgentResult, SourceRef
from app.api.interface import create_app
from app.auth.service import AuthService
from app.channels.interface import ConversationService
from app.core.db import Database
from app.core.settings import Settings
from tests.integration.fakes import PROPOSAL, FakeEngine, FakeModel
from tests.integration.helpers import ORIGIN, setup_code, wait_until

pytestmark = pytest.mark.anyio

PASSWORD = "ein-langes-test-passwort"
ANSWER = AgentResult(
    outcome="answer",
    code="ok",
    model="fake",
    text="Vierzehn Tage [Q1].",
    sources=(
        SourceRef(
            label="Q1",
            source="files",
            external_id="oeffentlich/rueckgabe-und-reklamation.md",
            title="Rückgabe",
            heading="Fristen",
        ),
    ),
)


class Person:
    """A signed-in person with their own session."""

    def __init__(self, http: httpx2.AsyncClient) -> None:
        self.http = http
        self.csrf: dict[str, str] = {}

    async def sign_in(self, email: str, code: str) -> None:
        await self.http.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        await self._refresh()
        setup = await self.http.post(
            "/api/auth/totp/setup", json={"setup_code": code}, headers=self.csrf
        )
        code = pyotp.TOTP(setup.json()["secret"]).now()
        await self.http.post("/api/auth/totp/confirm", json={"code": code}, headers=self.csrf)
        await self._refresh()

    async def _refresh(self) -> None:
        state = (await self.http.get("/api/auth/session")).json()
        self.csrf = {"X-CSRF-Token": state["csrf_token"]}

    async def get(self, path: str) -> httpx2.Response:
        return await self.http.get(f"/api{path}")

    async def post(self, path: str, body: object = None) -> httpx2.Response:
        return await self.http.post(f"/api{path}", json=body, headers=self.csrf)


class Chat:
    def __init__(self, service: AuthService, http: list[httpx2.AsyncClient], app: Any) -> None:
        self.service = service
        self.clients = http
        self.app = app

    async def person(self, role: str = "employee", area: str = "support") -> Person:
        email = f"{uuid.uuid4().hex}@beispiel.test"
        await self.service.create_user(email, f"Test {role}", PASSWORD, (role,), (area,))
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        )
        self.clients.append(http)
        person = Person(http)
        await person.sign_in(email, await setup_code(self.service, email))
        return person


@pytest.fixture
async def chat(
    migrated: Settings,
    database: Database,
    service: AuthService,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Chat]:
    # A test can choose the model result with indirect parametrization; by default a proposal.
    result: AgentResult = getattr(request, "param", PROPOSAL)
    fast = {"dispatcher_interval_seconds": 0.1, "chat_follow_seconds": 0.1}
    app = create_app(
        settings=migrated.model_copy(update=fast),
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: FakeModel(result),
    )
    clients: list[httpx2.AsyncClient] = []
    async with app.router.lifespan_context(app):
        yield Chat(service, clients, app)
        for client in clients:
            await client.aclose()


HAIKU_45 = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
GPT_OSS_120B = "openai.gpt-oss-120b-1:0"
SONNET_VERTEX = "vertex:eu:claude-sonnet-5-5"


@pytest.fixture
async def bedrock_chat(
    migrated: Settings, database: Database, service: AuthService
) -> AsyncIterator[tuple[Chat, FakeModel]]:
    """The settings of real models with three allowed ones, one of them on Vertex AI (decision
    0062); the model itself stays a fake."""
    model = FakeModel(ANSWER)
    changes = {
        "dispatcher_interval_seconds": 0.1,
        "chat_follow_seconds": 0.1,
        "agent_model_mode": "live",
        "agent_daily_cost_limit_usd": Decimal(1),
        "agent_model": HAIKU_45,
        "agent_allowed_models": f"{HAIKU_45},{GPT_OSS_120B},{SONNET_VERTEX}",
        "vertex_project": "vertex-testprojekt",
    }
    app = create_app(
        settings=migrated.model_copy(update=changes),
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: model,
    )
    clients: list[httpx2.AsyncClient] = []
    async with app.router.lifespan_context(app):
        yield Chat(service, clients, app), model
        for client in clients:
            await client.aclose()


async def _replied(person: Person, conversation_id: str) -> dict[str, Any]:
    """The conversation once the agent has replied to the last message."""

    async def replied() -> bool:
        current = (await person.get(f"/conversations/{conversation_id}")).json()
        return bool(current["messages"][-1]["role"] == "agent")

    await wait_until(replied)
    result: dict[str, Any] = (await person.get(f"/conversations/{conversation_id}")).json()
    return result


async def test_only_people_who_may_decide_can_chat(chat: Chat) -> None:
    accounting = await chat.person("accounting", "finance")
    body = {"request_id": str(uuid.uuid4()), "text": "Hallo"}
    assert (await accounting.post("/conversations", body)).status_code == 403
    assert (await accounting.post("/slack/link-code")).status_code == 403
    assert (await accounting.get("/conversations")).json() == []


async def test_only_the_owner_sees_the_conversation(chat: Chat) -> None:
    owner, colleague = await chat.person(), await chat.person("management")
    body = {"request_id": str(uuid.uuid4()), "text": "Hallo"}
    started = (await owner.post("/conversations", body)).json()
    path = f"/conversations/{started['id']}"
    assert (await colleague.get(path)).status_code == 404
    again = {"request_id": str(uuid.uuid4()), "text": "Noch etwas"}
    assert (await colleague.post(f"{path}/messages", again)).status_code == 404
    assert (await colleague.get("/conversations")).json() == []
    assert [c["id"] for c in (await owner.get("/conversations")).json()] == [started["id"]]


async def test_recent_message_numbers_cover_a_window_of_the_own_chats(chat: Chat) -> None:
    """The live connection looks for these (decision 0040): the reply counts, not only events."""
    owner, colleague = await chat.person(), await chat.person("management")
    conversations: ConversationService = chat.app.state.services.conversations

    async def user_id(person: Person) -> uuid.UUID:
        return uuid.UUID((await person.get("/auth/session")).json()["user"]["id"])

    owner_id, colleague_id = await user_id(owner), await user_id(colleague)
    assert await conversations.recent_message_numbers(owner_id, 120) == frozenset()
    body = {"request_id": str(uuid.uuid4()), "text": "Hallo"}
    started = (await owner.post("/conversations", body)).json()
    shown = await _replied(owner, started["id"])
    numbers = await conversations.recent_message_numbers(owner_id, 120)
    assert len(numbers) == len(shown["messages"])
    assert await conversations.recent_message_numbers(colleague_id, 120) == frozenset()
    assert await conversations.recent_message_numbers(owner_id, 0) == frozenset()


async def test_chat_cases_hide_their_content_from_others(chat: Chat) -> None:
    owner, colleague = await chat.person(), await chat.person("management")
    marker = uuid.uuid4().hex
    body = {"request_id": str(uuid.uuid4()), "text": f"Vertraulich {marker}"}
    started = (await owner.post("/conversations", body)).json()
    replied = await _replied(owner, started["id"])
    assert replied["messages"][-1]["kind"] == "proposal"
    case_id = replied["messages"][-1]["case_id"]
    # The list marks the chat while its approval is open (decision 0051).
    (listed,) = (await owner.get("/conversations")).json()
    assert (listed["busy"], listed["waiting_approval"]) == (False, True)

    own = (await owner.get(f"/cases/{case_id}")).json()
    assert marker in own["request_text"]
    other = await colleague.get(f"/cases/{case_id}")
    assert other.status_code == 200
    assert marker not in other.text
    assert other.json()["request_text"].startswith("Chat-Nachricht")
    titles = [case["title"] for case in (await colleague.get("/cases")).json()]
    assert all(marker not in title for title in titles)
    # The approval stays visible: the colleague may decide about it.
    assert other.json()["approvals"][0]["can_decide"] is True


@pytest.mark.parametrize("chat", [ANSWER], indirect=True)
async def test_an_answer_names_the_document_of_each_source(chat: Chat) -> None:
    person = await chat.person()
    body = {"request_id": str(uuid.uuid4()), "text": "Wie lange kann ich zurückgeben?"}
    started = (await person.post("/conversations", body)).json()
    answer = (await _replied(person, started["id"]))["messages"][-1]
    assert answer["kind"] == "answer"
    assert answer["sources"] == [
        {
            "label": "Q1",
            "title": "Rückgabe",
            "heading": "Fristen",
            "source": "files",
            "external_id": "oeffentlich/rueckgabe-und-reklamation.md",
        }
    ]


async def test_without_real_models_there_is_nothing_to_choose(chat: Chat) -> None:
    person = await chat.person()
    # These tests run without a model (agent_model_mode disabled); the agent is a fake.
    none = {"id": "none", "label": "Kein Modell"}
    assert (await person.get("/models")).json() == {
        "choices": [],
        "defaults": {"triage": none, "support": none},
    }
    body = {"request_id": str(uuid.uuid4()), "text": "Hallo", "model": HAIKU_45}
    refused = await person.post("/conversations", body)
    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        "Dieses Modell kann nicht gewählt werden.",
    )
    assert (await person.post("/cases", body)).status_code == 422
    assert (await person.get("/conversations")).json() == []
    accounting = await chat.person("accounting", "finance")
    assert (await accounting.get("/models")).status_code == 403


async def test_a_person_chooses_among_the_allowed_models(
    bedrock_chat: tuple[Chat, FakeModel],
) -> None:
    """Decision 0054: the choice reaches the run of the chat and of a test request."""
    chat, model = bedrock_chat
    person = await chat.person()
    haiku = {"id": HAIKU_45, "label": "Claude Haiku 4.5"}
    assert (await person.get("/models")).json() == {
        "choices": [
            haiku,
            {"id": GPT_OSS_120B, "label": "gpt-oss-120b"},
            {"id": SONNET_VERTEX, "label": "Claude Sonnet 5.5 (Vertex)"},
        ],
        "defaults": {"triage": haiku, "support": haiku},
    }
    body = {"request_id": str(uuid.uuid4()), "text": "Hallo", "model": GPT_OSS_120B}
    started = (await person.post("/conversations", body)).json()
    assert started["model"] == GPT_OSS_120B
    reply = (await _replied(person, started["id"]))["messages"][-1]
    assert (reply["kind"], reply["model"]) == ("answer", "fake")
    test = {"request_id": str(uuid.uuid4()), "text": "Testanfrage", "model": SONNET_VERTEX}
    assert (await person.post("/cases", test)).status_code == 201

    async def both_ran() -> bool:
        return len(model.models) == 2

    await wait_until(both_ran)
    assert (model.tasks, model.models) == (["triage", "support"], [GPT_OSS_120B, SONNET_VERTEX])
    # Only models of the allowed list; the default of the code is not among them.
    for refused in ("eu.anthropic.claude-haiku-5-5", "vertex:eu:claude-opus-5-5"):
        other = {"request_id": str(uuid.uuid4()), "text": "Hallo", "model": refused}
        assert (await person.post("/conversations", other)).status_code == 422


async def test_a_link_code_is_shown_once_and_slack_is_off_without_tokens(chat: Chat) -> None:
    person = await chat.person()
    created = await person.post("/slack/link-code")
    assert created.status_code == 201
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", created.json()["code"])
    link = (await person.get("/slack/link")).json()
    assert link == {"enabled": False, "linked": False, "linked_at": None}
    unlinked = await person.post("/slack/unlink")
    assert unlinked.json()["linked"] is False
