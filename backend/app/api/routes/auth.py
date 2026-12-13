"""Login, second factor, session state and logout."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.schemas import (
    LoginRequest,
    PasswordChangeRequest,
    RecoveryCodesResponse,
    SecondFactorRequest,
    SessionResponse,
    StageResponse,
    TotpCodeRequest,
    TotpSetupRequest,
    TotpSetupResponse,
    UserResponse,
)
from app.api.security import (
    SESSION_COOKIE,
    OptionalSession,
    StateDep,
    clear_session_cookie,
    csrf_session,
    require_same_origin,
    require_stage,
    set_session_cookie,
)
from app.api.state import AppState
from app.auth.interface import (
    InvalidCredentialsError,
    InvalidSecondFactorError,
    InvalidSetupCodeError,
    PasswordPolicyError,
    SessionInfo,
    SessionStageError,
)

router = APIRouter(tags=["auth"])

log = logging.getLogger("app.auth")

SetupSession = Annotated[SessionInfo, Depends(require_stage("totp_setup_required"))]
SignedIn = Annotated[SessionInfo, Depends(require_stage("authenticated"))]
VerifySession = Annotated[SessionInfo, Depends(require_stage("totp_required"))]


def _address(request: Request) -> str | None:
    """Behind Caddy, uvicorn takes it from X-Forwarded-For, trusted only from Caddy."""
    return request.client.host if request.client else None


@contextmanager
def _checked(state: AppState, address: str | None) -> Iterator[None]:
    """One check of a password or code. While the address waits after too many failures, or
    while two of its checks still run, nothing is checked and nothing counts for an account."""
    with state.auth.throttle.attempt(address) as wait:
        if wait > 0:
            log.warning("auth.address_waiting seconds=%s", wait)
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"Zu viele Anmeldeversuche. Bitte in {wait} Sekunden erneut versuchen.",
                headers={"Retry-After": str(wait)},
            )
        yield


@router.get("/session")
async def session_state(state: StateDep, session: OptionalSession) -> SessionResponse:
    if session is None:
        return SessionResponse(stage="anonymous")
    user: UserResponse | None = None
    if session.stage == "authenticated":
        info = await state.auth.get_user_info(session.user_id)
        if info is not None:
            user = UserResponse(
                id=info.id,
                email=info.email,
                display_name=info.display_name,
                roles=list(info.roles),
                areas=list(info.areas),
            )
    return SessionResponse(stage=session.stage, csrf_token=session.csrf_token, user=user)


@router.post("/login", dependencies=[Depends(require_same_origin)])
async def login(
    body: LoginRequest, request: Request, response: Response, state: StateDep
) -> StageResponse:
    address = _address(request)
    with _checked(state, address):
        previous = request.cookies.get(SESSION_COOKIE)
        if previous:
            await state.auth.end_session(previous)
        try:
            new = await state.auth.authenticate(body.email, body.password, address)
        except InvalidCredentialsError:
            state.auth.throttle.failed(address)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Anmeldung fehlgeschlagen.") from None
    set_session_cookie(response, new.token)
    return StageResponse(stage=new.session.stage)


@router.post("/totp/setup")
async def totp_setup(
    body: TotpSetupRequest, request: Request, state: StateDep, session: SetupSession
) -> TotpSetupResponse:
    address = _address(request)
    with _checked(state, address):
        try:
            setup = await state.auth.begin_totp_setup(session.id, body.setup_code)
        except InvalidSetupCodeError:
            state.auth.throttle.failed(address)
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "Einrichtungscode ungültig oder abgelaufen."
            ) from None
    return TotpSetupResponse(
        otpauth_uri=setup.otpauth_uri, secret=setup.secret, qr_svg_data_uri=setup.qr_svg_data_uri
    )


@router.post("/totp/confirm")
async def totp_confirm(
    body: TotpCodeRequest,
    request: Request,
    response: Response,
    state: StateDep,
    session: SetupSession,
) -> RecoveryCodesResponse:
    address = _address(request)
    with _checked(state, address):
        try:
            enabled = await state.auth.confirm_totp_setup(session.id, body.code)
        except InvalidSecondFactorError:
            state.auth.throttle.failed(address)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Code ungültig.") from None
    state.auth.throttle.succeeded(address)
    set_session_cookie(response, enabled.new_session.token)
    return RecoveryCodesResponse(recovery_codes=list(enabled.recovery_codes))


@router.post("/totp/verify")
async def totp_verify(
    body: SecondFactorRequest,
    request: Request,
    response: Response,
    state: StateDep,
    session: VerifySession,
) -> StageResponse:
    address = _address(request)
    with _checked(state, address):
        try:
            new = await state.auth.verify_second_factor(
                session.id, code=body.code, recovery_code=body.recovery_code
            )
        except InvalidSecondFactorError:
            state.auth.throttle.failed(address)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Code ungültig.") from None
    state.auth.throttle.succeeded(address)
    set_session_cookie(response, new.token)
    return StageResponse(stage="authenticated")


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChangeRequest, request: Request, state: StateDep, session: SignedIn
) -> None:
    """The own password (11.12.2026): the current one confirms the change, like a login.

    Wrong attempts count for the address and the account; the other sessions end.
    """
    address = _address(request)
    with _checked(state, address):
        try:
            await state.auth.change_password(
                session.id, body.current_password, body.new_password, address
            )
        except PasswordPolicyError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
        except SessionStageError:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.") from None
        except InvalidCredentialsError:
            state.auth.throttle.failed(address)
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "Das bisherige Passwort stimmt nicht."
            ) from None


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    state: StateDep,
    _session: Annotated[SessionInfo, Depends(csrf_session)],
) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await state.auth.end_session(token)
    clear_session_cookie(response)
