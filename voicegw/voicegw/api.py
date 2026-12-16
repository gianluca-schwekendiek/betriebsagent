"""The client of api's phone endpoint: one event in, the actions out.

The prototype uses api's existing endpoint for sipgate Flow inside the Docker network (0065,
addendum); the shared secret is the webhook token, read again for every request like api does.
"""

import json
import logging
from pathlib import Path
from typing import Final

import aiohttp

from voicegw.protocol import Action, Event, parse_actions

log = logging.getLogger("voicegw.api")

TOKEN_HEADER: Final = "X-API-TOKEN"  # noqa: S105


class ApiError(Exception):
    """api did not answer with actions; the call cannot go on as planned."""


class ApiClient:
    def __init__(
        self,
        http: aiohttp.ClientSession,
        url: str,
        token_file: Path,
        *,
        timeout_seconds: float,
    ) -> None:
        self._http = http
        self._url = url
        self._token_file = token_file
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    def _token(self) -> str:
        try:
            return self._token_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            msg = "no webhook token"
            raise ApiError(msg) from exc

    async def send(self, event: Event) -> list[Action]:
        """Raises ApiError for anything but 200 with actions or 204."""
        session_id = event["session"]["id"]
        try:
            async with self._http.post(
                self._url,
                data=json.dumps(event),
                headers={"Content-Type": "application/json", TOKEN_HEADER: self._token()},
                timeout=self._timeout,
            ) as response:
                if response.status == 204:  # noqa: PLR2004
                    return []
                if response.status != 200:  # noqa: PLR2004
                    msg = f"status {response.status}"
                    raise ApiError(msg)
                payload = await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            msg = type(exc).__name__
            raise ApiError(msg) from exc
        try:
            return parse_actions(payload, session_id)
        except Exception as exc:
            msg = "invalid actions"
            raise ApiError(msg) from exc
