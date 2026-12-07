"""Connecting systems on the page Pipelines (decision 0053).

Management and admins see the templates and the connected systems; only admins connect and
disconnect. The credentials of a connection pass through once on their way to n8n: they are
neither stored, nor logged, nor sent back.
"""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.schemas import (
    ConnectionRequest,
    ConnectionResponse,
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
}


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
