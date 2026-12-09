"""Connecting systems on the page Pipelines (decision 0053).

Management and admins see the templates and the connected systems; only admins connect and
disconnect. The credentials of a connection pass through once on their way to n8n: they are
neither stored, nor logged, nor sent back.
"""

import secrets
import time
import uuid
from typing import Annotated, Final
from urllib.parse import urlencode

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from app.api.schemas import (
    ConnectionRequest,
    ConnectionResponse,
    GoogleFinishRequest,
    GoogleLinkResponse,
    GoogleStartRequest,
    SiteOptionResponse,
    TemplateFieldResponse,
    TemplateResponse,
)
from app.api.security import StateDep, WritingUser, require_roles
from app.auth.interface import ROLE_ADMIN, ROLE_MANAGEMENT, UserInfo
from app.workflows.interface import (
    ConnectionInfo,
    ConnectionNotOfferedError,
    InvalidConnectionError,
    UnknownTemplateError,
)

router = APIRouter(tags=["pipelines"])

Viewer = Annotated[UserInfo, Depends(require_roles(ROLE_MANAGEMENT, ROLE_ADMIN))]

_UNKNOWN: Final = "Diese Vorlage gibt es nicht."
_REFUSED: Final = {
    "configured_in_env": "Jira ist schon über JIRA_SITE_URL in der .env angebunden.",
    "oauth_only": "Gmail wird über die Anmeldung bei Google verbunden.",
    "google_not_set_up": "Erst den OAuth-Client mit google-key eingeben (docs/GMAIL.md).",
    "connect_unreachable": "Der Dienst n8n-connect ist nicht erreichbar.",
    "sign_in_invalid": (
        "Die Anmeldung ist abgelaufen, schon verwendet oder von einem anderen Konto gestartet."
    ),
}
_CALLBACK: Final = "/api/pipelines/oauth/google/callback"
# Sign-ins that were started (decision 0060): random value -> admin, Gmail API and end of
# validity. Each is used once; the API runs as one process, so a restart just asks for a new one.
_SIGN_IN_SECONDS: Final = 600
_MAX_SIGN_INS: Final = 100
_sign_ins: dict[str, tuple[uuid.UUID, str, float]] = {}


def _new_sign_in(user_id: uuid.UUID, site: str) -> str:
    now = time.monotonic()
    for key, (_, _, until) in list(_sign_ins.items()):
        if until < now:
            del _sign_ins[key]
    if len(_sign_ins) >= _MAX_SIGN_INS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Zu viele offene Anmeldungen.")
    state = secrets.token_urlsafe(32)
    _sign_ins[state] = (user_id, site, now + _SIGN_IN_SECONDS)
    return state


def _take_sign_in(state: str | None) -> tuple[uuid.UUID, str] | None:
    entry = _sign_ins.pop(state, None) if state else None
    if entry is None or entry[2] < time.monotonic():
        return None
    return entry[0], entry[1]


def _callback(request: Request) -> str:
    """As Google must know it exactly: the address the browser used, behind Caddy."""
    return str(request.base_url).rstrip("/") + _CALLBACK


def _back(result: str) -> RedirectResponse:
    return RedirectResponse(f"/pipelines?gmail={result}", status.HTTP_303_SEE_OTHER)


def _admin(user: UserInfo) -> UserInfo:
    """Writing needs the CSRF check of WritingUser as well as the role."""
    if ROLE_ADMIN not in user.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Keine Berechtigung.")
    return user


def _response(info: ConnectionInfo) -> ConnectionResponse:
    return ConnectionResponse(
        system=info.system,
        site=info.site,
        status=info.status,
        code=info.code,
        changed_at=info.changed_at,
    )


@router.get("/pipelines/templates")
async def templates(state: StateDep, user: Viewer) -> list[TemplateResponse]:
    may_connect = ROLE_ADMIN in user.roles
    return [
        TemplateResponse(
            system=t.system,
            label=t.label,
            site_label=t.site_label,
            site_hint=t.site_hint,
            fields=[
                TemplateFieldResponse(name=f.name, label=f.label, secret=f.secret) for f in t.fields
            ],
            unavailable=_REFUSED.get(t.unavailable, t.unavailable) if t.unavailable else None,
            may_connect=may_connect and t.unavailable is None,
            oauth=t.oauth,
            site_options=[
                SiteOptionResponse(site=site, label=label) for site, label in t.site_options
            ],
        )
        for t in state.workflows.connections.catalog()
    ]


@router.get("/pipelines/connections")
async def connections(state: StateDep, _: Viewer) -> list[ConnectionResponse]:
    return [_response(c) for c in await state.workflows.connections.list_connections()]


@router.post("/pipelines/connections")
async def connect(
    body: ConnectionRequest, state: StateDep, user: WritingUser
) -> ConnectionResponse:
    _admin(user)
    try:
        info = await state.workflows.connections.connect(
            body.system, body.site, body.values, user.id
        )
    except UnknownTemplateError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _UNKNOWN) from None
    except InvalidConnectionError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except ConnectionNotOfferedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, _REFUSED.get(exc.code, exc.code)) from None
    return _response(info)


@router.delete("/pipelines/connections/{system}")
async def disconnect(system: str, state: StateDep, user: WritingUser) -> ConnectionResponse:
    _admin(user)
    try:
        info = await state.workflows.connections.disconnect(system, user.id)
    except UnknownTemplateError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _UNKNOWN) from None
    return _response(info)


@router.post("/pipelines/oauth/google/start")
async def google_start(
    request: Request,
    state: StateDep,
    user: WritingUser,
    data: Annotated[GoogleStartRequest | None, Body()] = None,
) -> GoogleLinkResponse:
    """Gmail (decision 0060): the address of Google's sign-in; the browser goes there. Without
    a site Google's Gmail; the tests choose the mock's."""
    _admin(user)
    try:
        site = state.workflows.connections.gmail_site(data.site if data is not None else None)
    except InvalidConnectionError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    sign_in = _new_sign_in(user.id, site)
    try:
        url = await state.workflows.connections.gmail_link(sign_in, _callback(request), site)
    except ConnectionNotOfferedError as exc:
        _sign_ins.pop(sign_in, None)
        raise HTTPException(status.HTTP_409_CONFLICT, _REFUSED.get(exc.code, exc.code)) from None
    return GoogleLinkResponse(url=url)


@router.get(_CALLBACK.removeprefix("/api"))
async def google_callback(
    *,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    sign_in: Annotated[str | None, Query(alias="state", max_length=512)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> RedirectResponse:
    """Google sends the browser back here. The session cookie is SameSite=Strict and does not
    come along after a redirect from Google, so the page Pipelines finishes the connection."""
    if error is not None or not code or not sign_in:
        return _back("denied")
    query = urlencode({"gmail_state": sign_in, "gmail_code": code})
    return RedirectResponse(f"/pipelines?{query}", status.HTTP_303_SEE_OTHER)


@router.post("/pipelines/oauth/google/finish")
async def google_finish(
    data: GoogleFinishRequest, request: Request, state: StateDep, user: WritingUser
) -> ConnectionResponse:
    """Only the admin who started the sign-in finishes it, once; the code goes to n8n-connect,
    the token never reaches the app."""
    _admin(user)
    started = _take_sign_in(data.state)
    if started is None or started[0] != user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, _REFUSED["sign_in_invalid"])
    connections = state.workflows.connections
    info = await connections.connect_gmail(data.code, _callback(request), started[1], user.id)
    return _response(info)
