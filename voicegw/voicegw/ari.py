"""A small client of the Asterisk REST Interface (ARI): the calls voicegw needs, nothing more.

Asterisk docs: https://docs.asterisk.org/Latest_API/API_Documentation/Asterisk_REST_Interface/
ARI is reachable only inside the Docker network of the prototype; the password comes from a file.
"""

import json
import logging
from collections.abc import AsyncIterator, Mapping
from typing import Any, Final

import aiohttp

log = logging.getLogger("voicegw.ari")

# Set on a websocket channel by chan_websocket; ari.conf lists it in `channelvars`.
CONNECTION_ID: Final = "MEDIA_WEBSOCKET_CONNECTION_ID"


class AriError(Exception):
    """Asterisk refused a request or could not be reached."""


class Ari:
    def __init__(
        self,
        http: aiohttp.ClientSession,
        base_url: str,
        user: str,
        password: str,
        app: str,
        *,
        timeout_seconds: float = 5.0,
    ) -> None:
        self._http = http
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": aiohttp.encode_basic_auth(user, password)}
        self.app = app
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def _request(
        self, method: str, path: str, params: Mapping[str, str] | None = None
    ) -> Any:
        try:
            async with self._http.request(
                method,
                f"{self._base}/ari/{path}",
                params=params,
                headers=self._headers,
                timeout=self._timeout,
            ) as response:
                if response.status >= 300:  # noqa: PLR2004
                    msg = f"{method} {path.split('?', maxsplit=1)[0]} gave {response.status}"
                    raise AriError(msg)
                if response.status == 204 or not response.content_length:  # noqa: PLR2004
                    return None
                return await response.json()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise AriError(type(exc).__name__) from exc

    async def answer(self, channel_id: str) -> None:
        await self._request("POST", f"channels/{channel_id}/answer")

    async def hangup(self, channel_id: str) -> None:
        """Hang up; a channel that is already gone is no error."""
        try:
            await self._request("DELETE", f"channels/{channel_id}")
        except AriError as exc:
            if "404" not in str(exc):
                raise

    async def variable(self, channel_id: str, name: str) -> str | None:
        try:
            result = await self._request(
                "GET", f"channels/{channel_id}/variable", {"variable": name}
            )
        except AriError:
            return None
        value = result.get("value") if isinstance(result, dict) else None
        return value if isinstance(value, str) else None

    async def external_media(self, channel_id: str, *, audio_format: str) -> str:
        """Create the websocket channel for the audio of a call and return its connection id.

        Asterisk waits for voicegw to connect to /media/<connection id> (connection type
        server); control messages are JSON (transport data `f(json)`).
        """
        result = await self._request(
            "POST",
            "channels/externalMedia",
            {
                "app": self.app,
                "channelId": channel_id,
                "external_host": "INCOMING",
                "transport": "websocket",
                "encapsulation": "none",
                "connection_type": "server",
                "format": audio_format,
                "transport_data": "f(json)",
            },
        )
        variables = result.get("channelvars") if isinstance(result, dict) else None
        connection = variables.get(CONNECTION_ID) if isinstance(variables, dict) else None
        if not isinstance(connection, str) or not connection:
            connection = await self.variable(channel_id, CONNECTION_ID)
        if not connection:
            msg = "no media connection id"
            raise AriError(msg)
        return connection

    async def create_bridge(self, bridge_id: str) -> None:
        await self._request("POST", f"bridges/{bridge_id}", {"type": "mixing"})

    async def add_to_bridge(self, bridge_id: str, channel_id: str) -> None:
        await self._request("POST", f"bridges/{bridge_id}/addChannel", {"channel": channel_id})

    async def delete_bridge(self, bridge_id: str) -> None:
        try:
            await self._request("DELETE", f"bridges/{bridge_id}")
        except AriError as exc:
            if "404" not in str(exc):
                raise

    async def originate(self, channel_id: str, *, endpoint: str, app_args: str) -> None:
        """Dial `endpoint` and put the new channel into this Stasis application."""
        await self._request(
            "POST",
            "channels",
            {
                "endpoint": endpoint,
                "app": self.app,
                "appArgs": app_args,
                "channelId": channel_id,
                "timeout": "30",
            },
        )

    async def events(self) -> AsyncIterator[dict[str, Any]]:
        """The events of this application until the connection ends."""
        url = f"{self._base}/ari/events"
        async with self._http.ws_connect(
            url, params={"app": self.app}, headers=self._headers, heartbeat=30
        ) as socket:
            async for message in socket:
                if message.type != aiohttp.WSMsgType.TEXT:
                    continue
                try:
                    event = json.loads(message.data)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    yield event
