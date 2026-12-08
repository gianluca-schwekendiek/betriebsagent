"""Ticket actions: formats, the configured system and the list of people to assign to."""

from typing import Any

import pytest

from app.approvals.interface import (
    ACTION_RULES,
    ASSIGN_TICKET,
    COMMENT_TICKET,
    CREATE_TICKET,
    SET_TICKET_STATUS,
    ActionPolicy,
    AssignTicketAction,
    CommentTicketAction,
    InvalidActionError,
    InvalidAssigneesError,
    SetTicketStatusAction,
    parse_assignees,
    validate_action,
)
from app.core.settings import Settings

MOCK = ActionPolicy(ticket_system="mock-tickets", assignees={"support-1": "support-1"})
JIRA = ActionPolicy(ticket_system="jira", assignees={"Team Support": "5b10a2844c20165700ede21g"})
SECRET = "geheim-K-42"


def _validate(action: str, system: str, args: dict[str, Any], policy: ActionPolicy) -> object:
    rule = ACTION_RULES[action]
    return validate_action(action, rule.version, system, "support", args, policy=policy)


@pytest.mark.parametrize(
    ("action", "args", "kind"),
    [
        (COMMENT_TICKET, {"ticket_id": "T-5001", "text": "Zeile 1\nZeile 2"}, CommentTicketAction),
        (
            SET_TICKET_STATUS,
            {"ticket_id": "T-5001", "status": "in_progress"},
            SetTicketStatusAction,
        ),
        (
            ASSIGN_TICKET,
            {"ticket_id": "T-5001", "assignee_name": "support-1", "assignee_id": "support-1"},
            AssignTicketAction,
        ),
    ],
)
def test_new_actions_are_valid_for_the_mock(action: str, args: dict[str, Any], kind: type) -> None:
    assert isinstance(_validate(action, "mock-tickets", args, MOCK), kind)


@pytest.mark.parametrize(
    ("action", "args", "fields"),
    [
        (COMMENT_TICKET, {"ticket_id": "T-5001", "text": ""}, ("text",)),
        (COMMENT_TICKET, {"ticket_id": "../T-1", "text": "x"}, ("ticket_id",)),
        (COMMENT_TICKET, {"ticket_id": "T-5001"}, ("text",)),
        (COMMENT_TICKET, {"ticket_id": "T-5001", "text": "x", "status": "closed"}, ("status",)),
        (SET_TICKET_STATUS, {"ticket_id": "T-5001", "status": "waiting"}, ("status",)),
        (
            ASSIGN_TICKET,
            {"ticket_id": "T-5001", "assignee_name": "support-2", "assignee_id": "support-2"},
            ("assignee_name", "assignee_id"),
        ),
        (
            ASSIGN_TICKET,
            {"ticket_id": "T-5001", "assignee_name": "support-1", "assignee_id": SECRET},
            ("assignee_name", "assignee_id"),
        ),
    ],
    ids=str,
)
def test_invalid_actions_name_fields_never_values(
    action: str, args: dict[str, Any], fields: tuple[str, ...]
) -> None:
    with pytest.raises(InvalidActionError) as error:
        _validate(action, "mock-tickets", args, MOCK)
    assert error.value.fields == fields
    assert SECRET not in str(error.value)


def test_only_the_configured_system_is_allowed() -> None:
    comment = {"ticket_id": "SCRUM-6", "text": "Danke"}
    assert isinstance(_validate(COMMENT_TICKET, "jira", comment, JIRA), CommentTicketAction)
    for system, policy in (("jira", MOCK), ("mock-tickets", JIRA), ("mock-crm", MOCK)):
        with pytest.raises(InvalidActionError) as error:
            _validate(COMMENT_TICKET, system, comment, policy)
        assert error.value.fields == ("system",)


@pytest.mark.parametrize("ticket_id", ["T-5001", "TEST-1", "SCRUM-0", "SCRUM-6x"])
def test_jira_accepts_only_tickets_of_its_space(ticket_id: str) -> None:
    with pytest.raises(InvalidActionError) as error:
        _validate(SET_TICKET_STATUS, "jira", {"ticket_id": ticket_id, "status": "closed"}, JIRA)
    assert error.value.fields == ("ticket_id",)


@pytest.mark.parametrize("ticket_id", ["0", "SCRUM-6", "T-5001", "12345678901", "1 "])
def test_zammad_accepts_only_its_numeric_ticket_ids(ticket_id: str) -> None:
    zammad = ActionPolicy(ticket_system="zammad")
    args = {"ticket_id": "12", "status": "closed"}
    assert _validate(SET_TICKET_STATUS, "zammad", args, zammad) is not None
    with pytest.raises(InvalidActionError) as error:
        _validate(SET_TICKET_STATUS, "zammad", args | {"ticket_id": ticket_id}, zammad)
    assert error.value.fields == ("ticket_id",)


def test_create_ticket_has_no_ticket_id() -> None:
    args = {
        "subject": "Drucker",
        "description": "",
        "category": "general",
        "urgency": "normal",
        "contact_id": None,
    }
    assert _validate(CREATE_TICKET, "jira", args, JIRA) is not None


def test_assignees_are_parsed() -> None:
    parsed = parse_assignees(" Team Support = 5b10a:8-x_y , support-1=support-1")
    assert parsed == {"Team Support": "5b10a:8-x_y", "support-1": "support-1"}
    assert parse_assignees("") == {}


@pytest.mark.parametrize(
    "value",
    [
        "no-separator",
        f"name={SECRET}/x",
        "=id-only",
        "a=1,a=2",
        "a=1,b=1",
        "zeile\numbruch=1",
        "a=" + "x" * 101,
    ],
)
def test_malformed_assignees_are_refused_without_the_value(value: str) -> None:
    with pytest.raises(InvalidAssigneesError) as error:
        parse_assignees(value)
    assert SECRET not in str(error.value)


def test_the_mock_team_is_the_default_only_for_the_mock() -> None:
    mock = ActionPolicy.from_settings(Settings(ticket_system="mock-tickets"))
    jira = ActionPolicy.from_settings(Settings(ticket_system="jira"))
    configured = ActionPolicy.from_settings(
        Settings(ticket_system="mock-tickets", ticket_assignees="Anna=a-1")
    )
    assert mock.assignees == {"support-1": "support-1", "support-2": "support-2"}
    assert jira.assignees == {}
    assert configured.assignees == {"Anna": "a-1"}


def test_each_ticket_system_has_its_own_list_of_people() -> None:
    """08.12.2026: an approval of another system is checked against that system's list."""
    policy = ActionPolicy.from_settings(
        Settings(
            ticket_system="zammad",
            ticket_assignees="Anna=a-1",
            ticket_assignees_jira="Team Support=acc-1",
            ticket_assignees_zammad="Team Support=3",
        )
    )
    assert dict(policy.assignees) == {"Team Support": "3"}
    assert dict(policy.assignees_for("mock-tickets")) == {"Anna": "a-1"}
    assert dict(policy.assignees_for("jira")) == {"Team Support": "acc-1"}
    # Without a list, the mock still has its team, whatever system is configured.
    assert dict(
        ActionPolicy.from_settings(Settings(ticket_system="jira")).assignees_for("mock-tickets")
    ) == {"support-1": "support-1", "support-2": "support-2"}


@pytest.mark.parametrize("value", ["Team=a-1", "Team=1", "Team=0", "Team=3x"])
def test_zammad_people_are_numbers_from_two(value: str) -> None:
    with pytest.raises(InvalidAssigneesError, match="TICKET_ASSIGNEES_ZAMMAD"):
        parse_assignees(value, "zammad")
    assert parse_assignees("Team=2,Zweit=31", "zammad") == {"Team": "2", "Zweit": "31"}
