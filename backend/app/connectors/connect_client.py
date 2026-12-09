"""Client of the helper service n8n-connect (decision 0053): imports and publishes in n8n.

The requests carry the credentials of the connected system. They are sent once and never logged;
errors name only the step and a code.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any, Final, Protocol

import httpx2

from app.core.settings import Settings

# Importing and publishing load the n8n CLI each time; a connection takes several calls.
_TIMEOUT_SECONDS: Final = 200.0
_CONNECT_SECONDS: Final = 5.0


# Reasons n8n-connect gives for a failed Google sign-in (ops/n8n/connect/server.js).
_GOOGLE_CODES: Final = frozenset(
    {"google_not_set_up", "google_unreachable", "google_refused", "no_refresh_token"}
)


def _error_code(reply: httpx2.Response) -> str:
    try:
        answer = reply.json()
    except ValueError:
        return ""
    return str(answer.get("error", "")) if isinstance(answer, dict) else ""


class ConnectServiceError(Exception):
    """The helper service refused or failed. `code` is safe to store and show."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ConnectService(Protocol):
    async def import_items(
        self, credentials: Sequence[dict[str, Any]], workflows: Sequence[dict[str, Any]]
    ) -> None: ...

    async def google_link(self, state: str, redirect_uri: str, *, mock: bool) -> str:
        """The address of Google's sign-in for Gmail (decision 0060); with `mock` the mock's,
        with a fixed test client instead of the one from google-key."""
        ...

    async def google_connect(
        self, code: str, redirect_uri: str, credential: dict[str, str], *, mock: bool
    ) -> None:
        """Exchanges the code and creates the credential in n8n, which may send it only to the
        Gmail API (or the mock); the token never comes back."""
        ...

    async def publish(self, ids: Sequence[str]) -> None: ...

    async def unpublish(self, ids: Sequence[str]) -> None: ...


class HttpConnectService:
    def __init__(self, http: httpx2.AsyncClient) -> None:
        self._http = http

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            reply = await self._http.post(path, json=body)
        except httpx2.RequestError:
            raise ConnectServiceError("connect_unreachable") from None
        if reply.status_code == httpx2.codes.BAD_REQUEST:
            raise ConnectServiceError("connect_refused")
        if reply.status_code == httpx2.codes.CONFLICT:
            # A known reason of the Google sign-in (decision 0060), never content.
            code = _error_code(reply)
            raise ConnectServiceError(code if code in _GOOGLE_CODES else "connect_refused")
        if reply.status_code != httpx2.codes.OK:
            raise ConnectServiceError("n8n_cli_failed")
        try:
            answer = reply.json()
        except ValueError:
            raise ConnectServiceError("n8n_cli_failed") from None
        return answer if isinstance(answer, dict) else {}

    async def google_link(self, state: str, redirect_uri: str, *, mock: bool) -> str:
        answer = await self._post(
            "/oauth/google/link", {"state": state, "redirect_uri": redirect_uri, "mock": mock}
        )
        url = answer.get("url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://mocks:")):
            raise ConnectServiceError("connect_refused")
        return url

    async def google_connect(
        self, code: str, redirect_uri: str, credential: dict[str, str], *, mock: bool
    ) -> None:
        await self._post(
            "/oauth/google/connect",
            {"code": code, "redirect_uri": redirect_uri, "credential": credential, "mock": mock},
        )

    async def import_items(
        self, credentials: Sequence[dict[str, Any]], workflows: Sequence[dict[str, Any]]
    ) -> None:
        await self._post(
            "/import", {"credentials": list(credentials), "workflows": list(workflows)}
        )

    async def publish(self, ids: Sequence[str]) -> None:
        await self._post("/publish", {"ids": list(ids)})

    async def unpublish(self, ids: Sequence[str]) -> None:
        await self._post("/unpublish", {"ids": list(ids)})


@asynccontextmanager
async def open_connect_service(settings: Settings) -> AsyncIterator[ConnectService]:
    token = settings.read_secret("n8n_connect_token").get_secret_value()
    async with httpx2.AsyncClient(
        base_url=settings.n8n_connect_url,
        headers={"X-Connect-Token": token},
        timeout=httpx2.Timeout(_TIMEOUT_SECONDS, connect=_CONNECT_SECONDS),
        # No proxy settings from the environment: the credentials stay in the compose network.
        trust_env=False,
    ) as http:
        yield HttpConnectService(http)
