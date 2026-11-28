"""Login, second factor, session state and logout."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.schemas import (
    LoginRequest,
    RecoveryCodesResponse,
    SecondFactorRequest,
    SessionResponse,
    StageResponse,
    TotpCodeRequest,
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
from app.auth.interface import InvalidCredentialsError, InvalidSecondFactorError, SessionInfo

router = APIRouter(tags=["auth"])

SetupSession = Annotated[SessionInfo, Depends(require_stage("totp_setup_required"))]
VerifySession = Annotated[SessionInfo, Depends(require_stage("totp_required"))]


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
    previous = request.cookies.get(SESSION_COOKIE)
    if previous:
        await state.auth.end_session(previous)
    try:
        new = await state.auth.authenticate(body.email, body.password)
    except InvalidCredentialsError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Anmeldung fehlgeschlagen.") from None
    set_session_cookie(response, new.token)
    return StageResponse(stage=new.session.stage)


@router.post("/totp/setup")
async def totp_setup(state: StateDep, session: SetupSession) -> TotpSetupResponse:
    setup = await state.auth.begin_totp_setup(session.id)
    return TotpSetupResponse(
        otpauth_uri=setup.otpauth_uri, secret=setup.secret, qr_svg_data_uri=setup.qr_svg_data_uri
    )


@router.post("/totp/confirm")
async def totp_confirm(
    body: TotpCodeRequest, response: Response, state: StateDep, session: SetupSession
) -> RecoveryCodesResponse:
    try:
        enabled = await state.auth.confirm_totp_setup(session.id, body.code)
    except InvalidSecondFactorError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Code ungültig.") from None
    set_session_cookie(response, enabled.new_session.token)
    return RecoveryCodesResponse(recovery_codes=list(enabled.recovery_codes))


@router.post("/totp/verify")
async def totp_verify(
    body: SecondFactorRequest, response: Response, state: StateDep, session: VerifySession
) -> StageResponse:
    try:
        new = await state.auth.verify_second_factor(
            session.id, code=body.code, recovery_code=body.recovery_code
        )
    except InvalidSecondFactorError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Code ungültig.") from None
    set_session_cookie(response, new.token)
    return StageResponse(stage="authenticated")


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
