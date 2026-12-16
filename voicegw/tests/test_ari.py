import asyncio
import base64
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp
import pytest
from aiohttp import web

from voicegw.ari import Ari, AriError

Seen = list[tuple[str, str, dict[str, str], str | None]]


def _run(
    routes: Callable[[web.Application, Seen], None],
    action: Callable[[Ari], Awaitable[Any]],
) -> tuple[Any, Seen]:
    seen: Seen = []

    async def go() -> Any:
        app = web.Application()
        routes(app, seen)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
        try:
            async with aiohttp.ClientSession() as http:
                ari = Ari(http, f"http://127.0.0.1:{port}", "voicegw", "pw", "voicegw")
                return await action(ari)
        finally:
            await runner.cleanup()

    return asyncio.run(go()), seen


def _record(seen: Seen, status: int = 200, body: object = None) -> Any:
    async def handler(request: web.Request) -> web.StreamResponse:
        seen.append(
            (
                request.method,
                request.path,
                dict(request.query),
                request.headers.get("Authorization"),
            )
        )
        if body is None:
            return web.Response(status=status if status != 200 else 204)
        return web.json_response(body, status=status)

    return handler


AUTH = "Basic " + base64.b64encode(b"voicegw:pw").decode()


def test_external_media_returns_the_connection_id() -> None:
    def routes(app: web.Application, seen: Seen) -> None:
        body = {"id": "m1", "channelvars": {"MEDIA_WEBSOCKET_CONNECTION_ID": "c-1"}}
        app.router.add_post("/ari/channels/externalMedia", _record(seen, body=body))

    result, seen = _run(routes, lambda ari: ari.external_media("m1", audio_format="slin"))
    assert result == "c-1"
    method, path, query, auth = seen[0]
    assert (method, path, auth) == ("POST", "/ari/channels/externalMedia", AUTH)
    assert query == {
        "app": "voicegw",
        "channelId": "m1",
        "external_host": "INCOMING",
        "transport": "websocket",
        "encapsulation": "none",
        "connection_type": "server",
        "format": "slin",
        "transport_data": "f(json)",
    }


def test_the_connection_id_is_read_from_the_variable_otherwise() -> None:
    def routes(app: web.Application, seen: Seen) -> None:
        app.router.add_post("/ari/channels/externalMedia", _record(seen, body={"id": "m1"}))
        app.router.add_get("/ari/channels/m1/variable", _record(seen, body={"value": "c-2"}))

    result, _ = _run(routes, lambda ari: ari.external_media("m1", audio_format="slin"))
    assert result == "c-2"


def test_bridge_answer_originate_and_hangup() -> None:
    def routes(app: web.Application, seen: Seen) -> None:
        app.router.add_route("*", "/ari/{tail:.*}", _record(seen))

    async def action(ari: Ari) -> None:
        await ari.answer("c1")
        await ari.create_bridge("b1")
        await ari.add_to_bridge("b1", "c1")
        await ari.originate("h1", endpoint="Local/7000@handover", app_args="handover")
        await ari.hangup("c1")
        await ari.delete_bridge("b1")

    _, seen = _run(routes, action)
    assert [(m, p) for m, p, _, _ in seen] == [
        ("POST", "/ari/channels/c1/answer"),
        ("POST", "/ari/bridges/b1"),
        ("POST", "/ari/bridges/b1/addChannel"),
        ("POST", "/ari/channels"),
        ("DELETE", "/ari/channels/c1"),
        ("DELETE", "/ari/bridges/b1"),
    ]
    assert seen[1][2] == {"type": "mixing"}
    assert seen[3][2] == {
        "endpoint": "Local/7000@handover",
        "app": "voicegw",
        "appArgs": "handover",
        "channelId": "h1",
        "timeout": "30",
    }


def test_gone_channels_are_no_error_but_other_failures_are() -> None:
    def routes(app: web.Application, seen: Seen) -> None:
        app.router.add_delete("/ari/channels/gone", _record(seen, status=404, body={}))
        app.router.add_post("/ari/channels/x/answer", _record(seen, status=500, body={}))

    _run(routes, lambda ari: ari.hangup("gone"))
    with pytest.raises(AriError, match="500"):
        _run(routes, lambda ari: ari.answer("x"))
