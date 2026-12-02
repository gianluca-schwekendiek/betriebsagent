"""Formats and rules of the actions that need an approval.

Every field of an action must be given: a missing value never gets a default, so an approved
action means exactly what was shown. An incompatible change needs a new `version`.
"""

import hashlib
import json
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

ActionName = Literal["create_ticket"]
CREATE_TICKET: Final = "create_ticket"


class InvalidActionError(Exception):
    """The action is not allowed or its arguments are invalid. Names fields, never values."""

    def __init__(self, *fields: str) -> None:
        super().__init__(", ".join(fields))
        self.fields = fields


class UnknownActionVersionError(Exception):
    """The stored action was created by an incompatible version of the code."""


def _is_control(char: str) -> bool:
    return unicodedata.category(char) == "Cc"


def _single_line(value: str) -> str:
    if any(_is_control(char) for char in value):
        msg = "must not contain control characters"
        raise ValueError(msg)
    return value


def _multi_line(value: str) -> str:
    if any(_is_control(char) and char not in "\n\t" for char in value):
        msg = "must not contain control characters except line breaks and tabs"
        raise ValueError(msg)
    return value


class CreateTicketAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    subject: Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_single_line)]
    description: Annotated[str, Field(max_length=20_000), AfterValidator(_multi_line)]
    category: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,30}$")]
    urgency: Literal["low", "normal", "high"]
    contact_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")] | None


@dataclass(frozen=True, slots=True)
class ActionRule:
    """Where an action may write and who may decide about it."""

    model: type[CreateTicketAction]
    version: int
    systems: frozenset[str]
    area: str
    roles: frozenset[str]


# The codes match app.auth.interface (checked by a test). Jira is deliberately not allowed yet.
ACTION_RULES: Final[Mapping[str, ActionRule]] = {
    CREATE_TICKET: ActionRule(
        model=CreateTicketAction,
        version=1,
        systems=frozenset({"mock-tickets"}),
        area="support",
        roles=frozenset({"employee", "management"}),
    )
}


def validate_action(
    action: str, version: int, system: str, area: str, args: Mapping[str, Any]
) -> CreateTicketAction:
    rule = ACTION_RULES.get(action)
    if rule is None:
        raise InvalidActionError("action")
    if version != rule.version:
        raise UnknownActionVersionError(f"{action} {version}")
    if system not in rule.systems:
        raise InvalidActionError("system")
    if area != rule.area:
        raise InvalidActionError("area")
    try:
        return rule.model.model_validate(dict(args))
    except ValidationError as exc:
        # Do not chain: the validation error contains the rejected values.
        fields = sorted({str(e["loc"][0]) if e["loc"] else "args" for e in exc.errors()})
        raise InvalidActionError(*fields) from None


def fingerprint(action: str, version: int, system: str, area: str, args: Mapping[str, Any]) -> str:
    """Identifies exactly one action with its arguments. It depends on content: never log it."""
    content = {
        "action": action,
        "version": version,
        "system": system,
        "area": area,
        "args": dict(args),
    }
    data = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()
