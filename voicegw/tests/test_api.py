import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web

from voicegw.api import TOKEN_HEADER, ApiClient, ApiError
from voicegw.protocol import Speak, session_end, user_speak

SID = "0123456789abcdef0123456789abcdef"
Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


def _run(handler: Handler, token_file: Path, event: dict[str, object]) -> list[object]:
    async def go() -> list[object]:
        app = web.Application()
        app.router.add_post("/api/phone/sipgate", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
        try:
            async with aiohttp.ClientSession() as http:
                client = ApiClient(
                    http,
                    f"http://127.0.0.1:{port}/api/phone/sipgate",
                    token_file,
                    timeout_seconds=2,
                )
                return list(await client.send(event))
        finally:
            await runner.cleanup()

    return asyncio.run(go())


@pytest.fixture
def token_file(tmp_path: Path) -> Path:
    path = tmp_path / "token"
    path.write_text("secret\n", encoding="utf-8")
    return path


def test_sends_the_event_with_the_token(token_file: Path) -> None:
    seen: dict[str, object] = {}

    async def handler(request: web.Request) -> web.Response:
        seen["token"] = request.headers.get(TOKEN_HEADER)
        seen["event"] = json.loads(await request.text())
        return web.json_response([{"type": "speak", "session_id": SID, "text": "Gern."}])

    actions = _run(handler, token_file, user_speak(SID, "Hallo", barged_in=False))
    assert seen == {"token": "secret", "event": user_speak(SID, "Hallo", barged_in=False)}
    assert actions == [Speak(text="Gern.", interruptible=False, input_timeout_seconds=None)]


def test_no_content_means_no_action(token_file: Path) -> None:
    async def handler(_request: web.Request) -> web.Response:
        return web.Response(status=204)

    assert _run(handler, token_file, session_end(SID)) == []


@pytest.mark.parametrize("status", [400, 401, 404, 500])
def test_errors_raise(token_file: Path, status: int) -> None:
    async def handler(_request: web.Request) -> web.Response:
        return web.Response(status=status)

    with pytest.raises(ApiError, match=str(status)):
        _run(handler, token_file, session_end(SID))


def test_invalid_actions_raise(token_file: Path) -> None:
    async def handler(_request: web.Request) -> web.Response:
        return web.json_response([{"type": "hangup", "session_id": "other"}])

    with pytest.raises(ApiError, match="invalid actions"):
        _run(handler, token_file, session_end(SID))


def test_missing_token_raises(tmp_path: Path) -> None:
    async def handler(_request: web.Request) -> web.Response:
        return web.Response(status=204)

    with pytest.raises(ApiError, match="token"):
        _run(handler, tmp_path / "missing", session_end(SID))
