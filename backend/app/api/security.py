"""Request checks: same origin (Fetch Metadata, Origin) and CSRF token for state changes."""

import hmac
from collections.abc import Awaitable, Callable, Mapping
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request, Response, status

from app.api.state import AppState
from app.approvals.interface import Decider
from app.auth.interface import SessionInfo, Stage, UserInfo

SESSION_COOKIE = "__Host-ba_session"
CSRF_HEADER = "X-CSRF-Token"


def get_state(request: Request) -> AppState:
    return cast("AppState", request.app.state.services)


StateDep = Annotated[AppState, Depends(get_state)]


def is_same_origin(headers: Mapping[str, str], public_origin: str) -> bool:
    """OWASP: Sec-Fetch-Site as primary signal, Origin as mandatory fallback."""
    site = headers.get("sec-fetch-site")
    if site is not None and site != "same-origin":
        return False
    origin = headers.get("origin")
    if origin is not None:
        return origin == public_origin
    return site == "same-origin"


def require_same_origin(request: Request, state: StateDep) -> None:
    if not is_same_origin(request.headers, state.settings.app_public_origin):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Anfrage abgelehnt.")


async def optional_session(request: Request, state: StateDep) -> SessionInfo | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return await state.auth.get_session(token)


OptionalSession = Annotated[SessionInfo | None, Depends(optional_session)]


async def csrf_session(request: Request, state: StateDep, session: OptionalSession) -> SessionInfo:
    """For state-changing requests within a session: check origin and synchronizer token."""
    require_same_origin(request, state)
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.")
    sent = request.headers.get(CSRF_HEADER, "")
    if not hmac.compare_digest(sent.encode(), session.csrf_token.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF-Token fehlt oder ist ungültig.")
    return session


def require_stage(stage: Stage) -> Callable[..., Awaitable[SessionInfo]]:
    async def dependency(
        session: Annotated[SessionInfo, Depends(csrf_session)],
    ) -> SessionInfo:
        if session.stage != stage:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Dieser Anmeldeschritt ist nicht möglich."
            )
        return session

    return dependency


async def current_user(state: StateDep, session: OptionalSession) -> UserInfo:
    if session is None or session.stage != "authenticated":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.")
    user = await state.auth.get_user_info(session.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.")
    return user


CurrentUser = Annotated[UserInfo, Depends(current_user)]


async def writing_user(
    state: StateDep, session: Annotated[SessionInfo, Depends(csrf_session)]
) -> UserInfo:
    """For state-changing requests: origin, CSRF token, full login and an active user.

    Roles and areas are read again for every request. `require_roles` alone checks no CSRF token.
    """
    return await current_user(state, session)


WritingUser = Annotated[UserInfo, Depends(writing_user)]


def to_decider(user: UserInfo) -> Decider:
    """Only from the session, never from data sent by the client."""
    return Decider(user_id=user.id, roles=frozenset(user.roles), areas=frozenset(user.areas))


def require_roles(*roles: str) -> Callable[..., Awaitable[UserInfo]]:
    """Dependency for endpoints restricted to at least one of the given roles."""

    async def dependency(user: Annotated[UserInfo, Depends(current_user)]) -> UserInfo:
        if not set(roles) & set(user.roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Keine Berechtigung.")
        return user

    return dependency


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, path="/", secure=True, httponly=True, samesite="strict"
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
