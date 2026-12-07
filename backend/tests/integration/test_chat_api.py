"""Web chat and Slack link through the HTTP API: roles, owners and the content of chat cases."""

import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pyotp
import pytest

from app.agent.interface import AgentResult, SourceRef
from app.api.interface import create_app
from app.auth.service import AuthService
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


async def test_a_link_code_is_shown_once_and_slack_is_off_without_tokens(chat: Chat) -> None:
    person = await chat.person()
    created = await person.post("/slack/link-code")
    assert created.status_code == 201
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", created.json()["code"])
    link = (await person.get("/slack/link")).json()
    assert link == {"enabled": False, "linked": False, "linked_at": None}
    unlinked = await person.post("/slack/unlink")
    assert unlinked.json()["linked"] is False
