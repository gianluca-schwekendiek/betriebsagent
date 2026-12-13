"""Live endpoint (decision 0040): handshake checks, change messages, session end and the limit."""

import asyncio
import uuid
from collections.abc import Collection
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import WebSocket, status

from app.api.routes import live
from app.api.security import SESSION_COOKIE
from app.auth.interface import SessionInfo, UserInfo

pytestmark = pytest.mark.anyio

ORIGIN = "https://localhost:8443"
TOKEN = "token"


class FakeSocket:
    """What the endpoint uses of a Starlette WebSocket."""

    def __init__(self, state: object, *, origin: str = ORIGIN, token: str | None = TOKEN) -> None:
        self.app = SimpleNamespace(state=SimpleNamespace(services=state))
        self.headers = {"origin": origin, "sec-fetch-site": "same-origin"}
        self.cookies = {SESSION_COOKIE: token} if token else {}
        self.accepted = False
        self.closed: int | None = None
        self.sent: list[dict[str, str]] = []
        self.gone = asyncio.Event()

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int) -> None:
        self.closed = code

    async def send_json(self, data: dict[str, str]) -> None:
        self.sent.append(data)

    async def receive(self) -> dict[str, Any]:
        await self.gone.wait()
        return {"type": "websocket.disconnect"}


USER_ID = uuid.UUID("00000000-0000-4000-8000-000000000040")


class FakeAuth:
    user_id = USER_ID

    def __init__(self) -> None:
        self.valid = True
        self.areas = ("support",)

    async def check_session(self, token: str) -> SessionInfo | None:
        if token != TOKEN or not self.valid:
            return None
        return cast("SessionInfo", SimpleNamespace(stage="authenticated", user_id=self.user_id))

    async def get_user_info(self, user_id: uuid.UUID) -> UserInfo:
        return cast("UserInfo", SimpleNamespace(id=user_id, areas=self.areas, roles=("employee",)))


class FakeAudit:
    def __init__(self) -> None:
        self.events: dict[str, set[int]] = {"support": set(), "finance": set()}
        self.asked: list[tuple[str, ...]] = []

    async def recent_event_numbers(self, areas: Collection[str], seconds: int) -> frozenset[int]:
        assert seconds == live.WINDOW_SECONDS
        self.asked.append(tuple(areas))
        return frozenset(n for area in areas for n in self.events[area])


class FakeConversations:
    def __init__(self) -> None:
        self.messages: set[int] = set()

    async def recent_message_numbers(self, owner_id: uuid.UUID, seconds: int) -> frozenset[int]:
        assert seconds == live.WINDOW_SECONDS
        if owner_id != USER_ID:
            return frozenset()
        return frozenset(self.messages)


def _state() -> SimpleNamespace:
    return SimpleNamespace(
        settings=SimpleNamespace(app_public_origin=ORIGIN),
        auth=FakeAuth(),
        audit=FakeAudit(),
        conversations=FakeConversations(),
    )


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "POLL_SECONDS", 0.01)


async def _run(socket: FakeSocket) -> asyncio.Task[None]:
    task = asyncio.create_task(live.live(cast("WebSocket", socket)))
    await asyncio.sleep(0.05)
    return task


async def _end(socket: FakeSocket, task: asyncio.Task[None]) -> None:
    socket.gone.set()
    await asyncio.wait_for(task, 1)


@pytest.mark.parametrize(
    ("origin", "token"), [("https://evil.example", TOKEN), (ORIGIN, None), (ORIGIN, "other")]
)
async def test_a_foreign_origin_or_a_missing_session_is_refused(
    origin: str, token: str | None
) -> None:
    socket = FakeSocket(_state(), origin=origin, token=token)
    await live.live(cast("WebSocket", socket))
    assert (socket.accepted, socket.closed) == (False, status.WS_1008_POLICY_VIOLATION)


async def test_a_new_event_in_the_own_areas_sends_one_message_without_content() -> None:
    state = _state()
    state.audit.events["support"] = {1}
    socket = FakeSocket(state)
    task = await _run(socket)
    assert (socket.accepted, socket.sent) == (True, [])

    state.audit.events["finance"].add(2)
    await asyncio.sleep(0.05)
    assert socket.sent == []

    state.audit.events["support"].add(3)
    await asyncio.sleep(0.05)
    assert socket.sent == [{"type": "changed"}]
    assert set(state.audit.asked) == {("support",)}
    await _end(socket, task)


async def test_a_chat_reply_after_the_last_event_sends_a_message_of_its_own() -> None:
    """The reply is stored about half a second after the last event of its case (12.12.2026):
    without a second message, the chat waited for the slow safety net."""
    state = _state()
    socket = FakeSocket(state)
    task = await _run(socket)
    state.audit.events["support"].add(1)
    await asyncio.sleep(0.05)
    assert socket.sent == [{"type": "changed"}]
    # The same number as the event: the two sequences are independent.
    state.conversations.messages.add(1)
    await asyncio.sleep(0.05)
    assert socket.sent == [{"type": "changed"}] * 2
    await _end(socket, task)


async def test_the_connection_ends_with_the_session_and_never_extends_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live, "SESSION_CHECK_SECONDS", 0.02)
    state = _state()
    socket = FakeSocket(state)
    task = await _run(socket)
    state.auth.valid = False
    await asyncio.wait_for(task, 1)
    assert socket.closed == live.CLOSE_SESSION_ENDED


async def test_changed_areas_apply_at_the_next_session_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live, "SESSION_CHECK_SECONDS", 0.02)
    state = _state()
    socket = FakeSocket(state)
    task = await _run(socket)
    state.auth.areas = ("finance",)
    await asyncio.sleep(0.1)
    assert ("finance",) in state.audit.asked
    await _end(socket, task)


async def test_connections_above_the_limit_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "MAX_CONNECTIONS", 1)
    state = _state()
    first = FakeSocket(state)
    task = await _run(first)
    second = FakeSocket(state)
    await live.live(cast("WebSocket", second))
    assert (second.accepted, second.closed) == (False, status.WS_1013_TRY_AGAIN_LATER)
    await _end(first, task)
    third = FakeSocket(state)
    task = await _run(third)
    assert third.accepted
    await _end(third, task)


async def test_one_person_cannot_take_the_places_of_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live, "MAX_PER_PERSON", 2)
    state = _state()
    open_pages = [FakeSocket(state) for _ in range(2)]
    tasks = [await _run(page) for page in open_pages]
    third = FakeSocket(state)
    await live.live(cast("WebSocket", third))
    assert (third.accepted, third.closed) == (False, status.WS_1013_TRY_AGAIN_LATER)
    other_state = _state()
    other_state.auth.user_id = uuid.UUID("00000000-0000-4000-8000-000000000041")
    other = FakeSocket(other_state)
    tasks.append(await _run(other))
    assert other.accepted
    for page, task in zip([*open_pages, other], tasks, strict=True):
        await _end(page, task)
    assert not live._Connections.per_person
