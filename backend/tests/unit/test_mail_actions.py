"""The approval `send_mail` (decision 0060): checks, chat text and the one write it causes."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest

from app.approvals.interface import (
    ACTION_RULES,
    SEND_MAIL,
    ActionPolicy,
    ApprovedAction,
    InvalidActionError,
    SendMailAction,
    validate_action,
)
from app.channels.render import describe
from app.connectors.interface import Message, MessageDraft
from app.core.settings import Settings
from app.workflows.execution import ActionExecutor

pytestmark = pytest.mark.anyio

ARGS: dict[str, Any] = {
    "recipients": ["kunde@beispiel.test"],
    "cc": ["kollegin@beispiel.test"],
    "subject": "Re: Frage zur Lieferung",
    "text": "Guten Tag,\n\ndie Ware kommt morgen.",
    "in_reply_to": "M-8001",
}
POLICY = ActionPolicy(ticket_system="mock-tickets")


def _check(args: dict[str, Any], system: str = "mock-mail", policy: ActionPolicy = POLICY) -> Any:
    rule = ACTION_RULES[SEND_MAIL]
    return validate_action(SEND_MAIL, rule.version, system, rule.area, args, policy=policy)


def test_a_mail_to_send_is_valid_for_the_configured_mailbox() -> None:
    checked = _check(ARGS)
    assert isinstance(checked, SendMailAction)
    assert checked.recipients == ["kunde@beispiel.test"]
    assert _check(ARGS | {"cc": [], "in_reply_to": None}).in_reply_to is None
    gmail = ActionPolicy(ticket_system="mock-tickets", mail_system="gmail")
    assert isinstance(_check(ARGS, "gmail", gmail), SendMailAction)
    with pytest.raises(InvalidActionError):
        _check(ARGS, "gmail")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("recipients", []),
        ("recipients", ["kunde@beispiel.test"] * 21),
        ("recipients", ["kunde@beispiel.test\r\nBcc: x@y.test"]),
        ("recipients", ["Kunde <kunde@beispiel.test>"]),
        ("recipients", ["a@b.test, c@d.test"]),
        ("recipients", "kunde@beispiel.test"),
        ("cc", ["keine-adresse"]),
        ("subject", "Zeile\nBcc: x@y.test"),
        ("subject", ""),
        ("text", ""),
        ("in_reply_to", "../M-8001"),
    ],
)
def test_invalid_mails_name_the_field_never_the_value(field: str, value: object) -> None:
    with pytest.raises(InvalidActionError) as caught:
        _check(ARGS | {field: value})
    assert caught.value.fields == (field,)
    assert str(caught.value) == field


def test_unknown_fields_are_refused() -> None:
    with pytest.raises(InvalidActionError):
        _check(ARGS | {"bcc": ["x@y.test"]})


def test_only_management_decides_and_the_conversation_stays() -> None:
    rule = ACTION_RULES[SEND_MAIL]
    assert rule.roles == {"management"}
    assert rule.changeable is not None
    assert "in_reply_to" not in rule.changeable


def test_the_chat_names_recipients_and_subject() -> None:
    text = describe(SEND_MAIL, ARGS | {"recipients": ["a@b.test", "c@d.test"]})
    assert text == "eine Mail an a@b.test, c@d.test senden: „Re: Frage zur Lieferung“"


class _Writer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, MessageDraft]] = []

    async def send_message(self, system: str, draft: MessageDraft) -> Message:
        self.sent.append((system, draft))
        return Message(
            source_system="mock-mail",
            external_id="M-8002",
            synced_at=datetime.now(UTC),
            status="sent",
            sender="postfach@agent.beispiel.test",
            recipients=draft.recipients,
            cc=draft.cc,
            subject=draft.subject,
            text=draft.text,
            created_at=datetime.now(UTC),
            thread_id="M-8001",
            in_reply_to=draft.in_reply_to,
            bulk=False,
            labels=(),
            attachments=(),
        )


async def test_an_approved_mail_is_sent_once_as_an_answer() -> None:
    writer = _Writer()

    @asynccontextmanager
    async def open_writer(_settings: Settings) -> AsyncIterator[Any]:
        yield writer

    executor = ActionExecutor(Settings(), open_writer)
    action = ApprovedAction(
        approval_id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        action=SEND_MAIL,
        system="mock-mail",
        args=_check(ARGS),
    )
    result = await executor.perform(action)
    assert (result.outcome, result.external_id) == ("executed", "M-8002")
    ((system, draft),) = writer.sent
    assert system == "mock-mail"
    assert draft == MessageDraft(
        recipients=("kunde@beispiel.test",),
        cc=("kollegin@beispiel.test",),
        subject="Re: Frage zur Lieferung",
        text="Guten Tag,\n\ndie Ware kommt morgen.",
        in_reply_to="M-8001",
    )
