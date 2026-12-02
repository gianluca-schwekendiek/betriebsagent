"""Formats and rules of the actions that need an approval.

Every field of an action must be given: a missing value never gets a default, so an approved
action means exactly what was shown. An incompatible change needs a new `version`.
"""

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any, Final, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from app.core.settings import Settings

ActionName = Literal["create_ticket", "comment_ticket", "set_ticket_status", "assign_ticket"]
CREATE_TICKET: Final = "create_ticket"
COMMENT_TICKET: Final = "comment_ticket"
SET_TICKET_STATUS: Final = "set_ticket_status"
ASSIGN_TICKET: Final = "assign_ticket"

# The ticket systems an action may write to; `ActionPolicy.ticket_system` picks one of them.
TicketSystem = Literal["mock-tickets", "jira"]
TICKET_SYSTEMS: Final = frozenset({"mock-tickets", "jira"})

# Ticket numbers per system, the same patterns as in the write pipelines.
_TICKET_IDS: Final[Mapping[str, re.Pattern[str]]] = {
    "mock-tickets": re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"),
    "jira": re.compile(r"SCRUM-[1-9][0-9]{0,9}"),
}
# The mock team from data/seed/tickets.csv: used when no list is set and the mock is the target.
_MOCK_ASSIGNEES: Final[Mapping[str, str]] = {"support-1": "support-1", "support-2": "support-2"}
_ASSIGNEE_NAME: Final = re.compile(r"[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß ._-]{0,49}")
# Jira account IDs and the mock's free text; at most 100 characters like TicketUpdate.assignee.
_ASSIGNEE_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_-]{0,99}")


class InvalidActionError(Exception):
    """The action is not allowed or its arguments are invalid. Names fields, never values."""

    def __init__(self, *fields: str) -> None:
        super().__init__(", ".join(fields))
        self.fields = fields


class UnknownActionVersionError(Exception):
    """The stored action was created by an incompatible version of the code."""


class InvalidAssigneesError(ValueError):
    """`TICKET_ASSIGNEES` is malformed. Names the position, never the value."""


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


def parse_assignees(value: str) -> dict[str, str]:
    """Parse comma-separated `name=id` pairs. Names and IDs must be unique."""
    result: dict[str, str] = {}
    if not value.strip():
        return result
    for position, pair in enumerate(value.split(","), start=1):
        name, sep, assignee_id = (part.strip() for part in pair.partition("="))
        if not sep or not _ASSIGNEE_NAME.fullmatch(name) or not _ASSIGNEE_ID.fullmatch(assignee_id):
            msg = f"TICKET_ASSIGNEES: entry {position} is not a valid name=id pair"
            raise InvalidAssigneesError(msg)
        if name in result or assignee_id in result.values():
            msg = f"TICKET_ASSIGNEES: entry {position} repeats a name or an id"
            raise InvalidAssigneesError(msg)
        result[name] = assignee_id
    return result


@dataclass(frozen=True, slots=True, kw_only=True)
class ActionPolicy:
    """What the configuration allows: the one ticket system and the people to assign to."""

    ticket_system: TicketSystem
    assignees: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def from_settings(cls, settings: Settings) -> ActionPolicy:
        """Raises InvalidAssigneesError, so a wrong list stops the start of the API."""
        assignees = parse_assignees(settings.ticket_assignees)
        if not assignees and settings.ticket_system == "mock-tickets":
            assignees = dict(_MOCK_ASSIGNEES)
        return cls(ticket_system=settings.ticket_system, assignees=assignees)


_TicketId = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_single_line)]


class CreateTicketAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    subject: Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_single_line)]
    description: Annotated[str, Field(max_length=20_000), AfterValidator(_multi_line)]
    category: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,30}$")]
    urgency: Literal["low", "normal", "high"]
    contact_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")] | None


class CommentTicketAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    ticket_id: _TicketId
    text: Annotated[str, Field(min_length=1, max_length=20_000), AfterValidator(_multi_line)]


class SetTicketStatusAction(BaseModel):
    """One change per action: the Jira pipeline accepts either a status or an assignee."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    ticket_id: _TicketId
    # `waiting` exists in the canonical model, but the Jira pipeline cannot set it.
    status: Literal["open", "in_progress", "closed"]


class AssignTicketAction(BaseModel):
    """Name and id both belong to the approved action, so a changed list cannot swap the person."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    ticket_id: _TicketId
    assignee_name: Annotated[str, Field(min_length=1, max_length=50)]
    assignee_id: Annotated[str, Field(min_length=1, max_length=100)]


TicketAction = CreateTicketAction | CommentTicketAction | SetTicketStatusAction | AssignTicketAction


@dataclass(frozen=True, slots=True)
class ActionRule:
    """Where an action may write and who may decide about it."""

    model: type[TicketAction]
    version: int
    systems: frozenset[str]
    area: str
    roles: frozenset[str]


def _ticket_rule(model: type[TicketAction]) -> ActionRule:
    return ActionRule(
        model=model,
        version=1,
        systems=TICKET_SYSTEMS,
        area="support",
        roles=frozenset({"employee", "management"}),
    )


# The codes match app.auth.interface (checked by a test). Of the systems, only the one in the
# policy is allowed at a time.
ACTION_RULES: Final[Mapping[str, ActionRule]] = {
    CREATE_TICKET: _ticket_rule(CreateTicketAction),
    COMMENT_TICKET: _ticket_rule(CommentTicketAction),
    SET_TICKET_STATUS: _ticket_rule(SetTicketStatusAction),
    ASSIGN_TICKET: _ticket_rule(AssignTicketAction),
}


def _check_policy(action: TicketAction, system: str, policy: ActionPolicy) -> None:
    ticket_id = getattr(action, "ticket_id", None)
    if ticket_id is not None and not _TICKET_IDS[system].fullmatch(ticket_id):
        raise InvalidActionError("ticket_id")
    if (
        isinstance(action, AssignTicketAction)
        and policy.assignees.get(action.assignee_name) != action.assignee_id
    ):
        raise InvalidActionError("assignee_name", "assignee_id")


def validate_action(
    action: str,
    version: int,
    system: str,
    area: str,
    args: Mapping[str, Any],
    *,
    policy: ActionPolicy,
) -> TicketAction:
    rule = ACTION_RULES.get(action)
    if rule is None:
        raise InvalidActionError("action")
    if version != rule.version:
        raise UnknownActionVersionError(f"{action} {version}")
    if system not in rule.systems or system != policy.ticket_system:
        raise InvalidActionError("system")
    if area != rule.area:
        raise InvalidActionError("area")
    try:
        checked = rule.model.model_validate(dict(args))
    except ValidationError as exc:
        # Do not chain: the validation error contains the rejected values.
        fields = sorted({str(e["loc"][0]) if e["loc"] else "args" for e in exc.errors()})
        raise InvalidActionError(*fields) from None
    _check_policy(checked, system, policy)
    return checked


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
