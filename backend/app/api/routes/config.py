"""Operating settings for admins (decisions 0034, 0046): show, change, reset and history.

Changes take effect without a restart: the modules read the values through `current_settings`.
"""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, status

from app.agent.interface import AGENT_TASKS, model_id_for
from app.api.routes.work import _names
from app.api.schemas import (
    ConfigChangeRequest,
    ConfigChangeResponse,
    ConfigEntryResponse,
    ConfigInfoResponse,
    ConfigResetRequest,
    ConfigResponse,
)
from app.api.security import StateDep, WritingUser, require_roles
from app.api.state import AppState
from app.approvals.interface import TICKET_SYSTEMS
from app.auth.interface import ROLE_ADMIN, UserInfo
from app.config.interface import (
    CONFIG_KEYS,
    RETENTION_KEY,
    ConfigConflictError,
    ConfigKey,
    InvalidConfigValueError,
    start_text,
)

router = APIRouter(tags=["config"])

Admin = Annotated[UserInfo, Depends(require_roles(ROLE_ADMIN))]

_CONFLICT: Final = "Der Wert wurde inzwischen geändert. Bitte die Seite neu laden."
_UNKNOWN: Final = "Diese Einstellung gibt es nicht."
_RETENTION_RULE: Final = "Löschfrist: Tage ab 1; leer schaltet die automatische Löschung ab."
_NO_START_VALUE: Final = "Die Löschfrist hat keinen Startwert; ein leerer Wert schaltet sie ab."
_HISTORY_LENGTH: Final = 50
# Five digits: the column is an integer, and more than 270 years make no sense.
_MAX_RETENTION_DIGITS: Final = 5


def _admin(user: UserInfo) -> UserInfo:
    """Writing needs the CSRF check of WritingUser as well as the role."""
    if ROLE_ADMIN not in user.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Keine Berechtigung.")
    return user


def _config_key(key: str) -> ConfigKey | None:
    return next((known for known in CONFIG_KEYS if known == key), None)


def _retention_text(days: int | None) -> str:
    return "" if days is None else str(days)


async def _response(state: AppState) -> ConfigResponse:
    stored = await state.config.stored()
    names = await _names(state, (value.changed_by for value in stored.values()))
    entries: list[ConfigEntryResponse] = []
    for key in CONFIG_KEYS:
        start = start_text(key, state.settings)
        value = stored.get(key)
        entries.append(
            ConfigEntryResponse(
                key=key,
                value=start if value is None else value.value,
                start_value=start,
                changed=value is not None,
                changed_at=None if value is None else value.changed_at,
                changed_by_name=(
                    None
                    if value is None or value.changed_by is None
                    else names.get(value.changed_by)
                ),
            )
        )
    # Kept by the privacy module; it has no start value, only on or off.
    entries.append(
        ConfigEntryResponse(
            key=RETENTION_KEY,
            value=_retention_text(await state.privacy.get_retention_days()),
            start_value=None,
            changed=False,
            changed_at=None,
            changed_by_name=None,
        )
    )
    cfg = state.settings
    open_approvals = await state.approvals.open_by_system()
    return ConfigResponse(
        entries=entries,
        info=ConfigInfoResponse(
            model_mode=cfg.agent_model_mode,
            region=cfg.bedrock_region,
            models={task: model_id_for(cfg, task) for task in AGENT_TASKS},
        ),
        open_approvals={system: open_approvals.get(system, 0) for system in sorted(TICKET_SYSTEMS)},
    )


@router.get("/config")
async def get_config(state: StateDep, _: Admin) -> ConfigResponse:
    return await _response(state)


async def _set_retention(state: AppState, body: ConfigChangeRequest, user: UserInfo) -> None:
    old = _retention_text(await state.privacy.get_retention_days())
    if body.expected != old:
        raise HTTPException(status.HTTP_409_CONFLICT, _CONFLICT)
    text = body.value.strip()
    days: int | None = None
    if text:
        if not (text.isascii() and text.isdigit() and len(text) <= _MAX_RETENTION_DIGITS):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _RETENTION_RULE)
        days = int(text)
        if days < 1:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _RETENTION_RULE)
    new = _retention_text(days)
    if new != old:
        await state.privacy.set_retention_days(days)
        await state.config.record(RETENTION_KEY, old, new, changed_by=user.id)


@router.post("/config/{key}")
async def set_value(
    key: str, body: ConfigChangeRequest, state: StateDep, user: WritingUser
) -> ConfigResponse:
    admin = _admin(user)
    if key == RETENTION_KEY:
        await _set_retention(state, body, admin)
        return await _response(state)
    config_key = _config_key(key)
    if config_key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _UNKNOWN)
    try:
        await state.config.set(
            config_key,
            body.value,
            expected=body.expected,
            base=state.settings,
            changed_by=admin.id,
        )
    except InvalidConfigValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except ConfigConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, _CONFLICT) from None
    return await _response(state)


@router.post("/config/{key}/reset")
async def reset_value(
    key: str, body: ConfigResetRequest, state: StateDep, user: WritingUser
) -> ConfigResponse:
    admin = _admin(user)
    if key == RETENTION_KEY:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NO_START_VALUE)
    config_key = _config_key(key)
    if config_key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _UNKNOWN)
    try:
        await state.config.reset(
            config_key, expected=body.expected, base=state.settings, changed_by=admin.id
        )
    except ConfigConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, _CONFLICT) from None
    return await _response(state)


@router.get("/config/history")
async def history(state: StateDep, _: Admin) -> list[ConfigChangeResponse]:
    changes = await state.config.history(_HISTORY_LENGTH)
    names = await _names(state, (change.changed_by for change in changes))
    return [
        ConfigChangeResponse(
            id=change.id,
            key=change.key,
            action=change.action,
            old_value=change.old_value,
            new_value=change.new_value,
            changed_at=change.changed_at,
            changed_by_name=None if change.changed_by is None else names.get(change.changed_by),
        )
        for change in changes
    ]
