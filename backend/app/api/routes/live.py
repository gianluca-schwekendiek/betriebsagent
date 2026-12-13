"""Live data of the dashboard (decision 0040): a WebSocket that only says that something changed.

The messages carry no content: the page reloads through the normal endpoints, which check the
rights as always. The connection checks the session regularly without extending it, so the idle
logout of decision 0026 stays in force.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from collections import Counter
from typing import ClassVar, Final, cast

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from app.api.security import SESSION_COOKIE, is_same_origin
from app.api.state import AppState
from app.auth.interface import UserInfo

log = logging.getLogger("app.api")

router = APIRouter(tags=["live"])

POLL_SECONDS: Final = 1.0
# What commits later than its creation time is still noticed within this window.
WINDOW_SECONDS: Final = 120
SESSION_CHECK_SECONDS: Final = 30.0
MAX_CONNECTIONS: Final = 100
# Open pages of one person; further ones poll instead, so nobody takes the places of the others.
MAX_PER_PERSON: Final = 5
# Private close code (4000-4999): the session has ended, the page shows the login.
CLOSE_SESSION_ENDED: Final = 4401
CHANGED: Final = {"type": "changed"}


class _Connections:
    """Open live connections of this process; a limit keeps the database load bounded."""

    count = 0
    per_person: ClassVar[Counter[uuid.UUID]] = Counter()


async def _user(state: AppState, token: str | None) -> UserInfo | None:
    if not token:
        return None
    session = await state.auth.check_session(token)
    if session is None or session.stage != "authenticated":
        return None
    return await state.auth.get_user_info(session.user_id)


async def _until_closed(websocket: WebSocket) -> None:
    """The page sends nothing; this only notices when it goes away."""
    with contextlib.suppress(WebSocketDisconnect):
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return


async def _recent(state: AppState, user: UserInfo) -> tuple[frozenset[int], frozenset[int]]:
    """The events of the person's areas and the messages of their own chats. The reply in a chat is
    stored shortly after the last event of its case, so events alone would reload too early."""
    return (
        await state.audit.recent_event_numbers(user.areas, WINDOW_SECONDS),
        await state.conversations.recent_message_numbers(user.id, WINDOW_SECONDS),
    )


async def _follow(websocket: WebSocket, state: AppState, token: str, user: UserInfo) -> None:
    closed = asyncio.create_task(_until_closed(websocket))
    try:
        seen_events, seen_messages = await _recent(state, user)
        checked = time.monotonic()
        while True:
            await asyncio.wait({closed}, timeout=POLL_SECONDS)
            if closed.done():
                return
            if time.monotonic() - checked >= SESSION_CHECK_SECONDS:
                current = await _user(state, token)
                if current is None:
                    await websocket.close(code=CLOSE_SESSION_ENDED)
                    return
                user, checked = current, time.monotonic()
            events, messages = await _recent(state, user)
            if events - seen_events or messages - seen_messages:
                await websocket.send_json(CHANGED)
            seen_events, seen_messages = events, messages
    finally:
        closed.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await closed


@router.websocket("/live")
async def live(websocket: WebSocket) -> None:
    state = cast("AppState", websocket.app.state.services)
    token = websocket.cookies.get(SESSION_COOKIE)
    # Closing before accepting answers the handshake with 403; there is no CORS for WebSockets.
    if not is_same_origin(websocket.headers, state.settings.app_public_origin):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    user = await _user(state, token)
    if user is None or token is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    own = _Connections.per_person[user.id]
    if _Connections.count >= MAX_CONNECTIONS or own >= MAX_PER_PERSON:
        log.warning("live connection refused: limit reached")
        await websocket.close(code=status.WS_1013_TRY_AGAIN_LATER)
        return
    _Connections.count += 1
    _Connections.per_person[user.id] += 1
    try:
        await websocket.accept()
        await _follow(websocket, state, token, user)
    except WebSocketDisconnect, RuntimeError:
        # The page went away while a message was being sent.
        log.info("live connection ended while sending")
    finally:
        _Connections.count -= 1
        _Connections.per_person[user.id] -= 1
        if not _Connections.per_person[user.id]:
            del _Connections.per_person[user.id]
