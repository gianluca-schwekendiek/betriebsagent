"""Who a mail of the agent goes to: the code says it, never the model (decision 0060)."""

import uuid
from typing import Any

import pytest

from app.workflows.mail_addresses import addressed, order_text
from app.workflows.models import MailCase

PROPOSED: dict[str, Any] = {
    "recipients": ["fremd@woanders.test"],
    "cc": ["mitleser@woanders.test"],
    "subject": "Re: Frage",
    "text": "Guten Tag",
    "in_reply_to": "M-9999",
}


def test_an_answer_goes_to_the_sender_of_the_mail_and_nobody_else() -> None:
    answered = MailCase(
        case_id=uuid.uuid4(), system="mock-mail", message_id="M-8001", sender="kunde@beispiel.test"
    )
    result = addressed(PROPOSED, answered, "Neue Mail: Frage")
    assert result == PROPOSED | {
        "recipients": ["kunde@beispiel.test"],
        "cc": [],
        "in_reply_to": "M-8001",
    }


def test_an_ordered_mail_goes_to_the_people_of_the_order() -> None:
    order = order_text(["a@beispiel.test", "b@beispiel.test"], "Termin am Montag")
    result = addressed(PROPOSED, None, order)
    assert result is not None
    assert result["recipients"] == ["a@beispiel.test", "b@beispiel.test"]
    assert (result["cc"], result["in_reply_to"]) == ([], None)


@pytest.mark.parametrize(
    ("wish", "accepted"),
    [("Schreibe an Fremd@Woanders.test wegen Montag", True), ("Schreibe wegen Montag", False)],
)
def test_without_the_field_only_people_named_in_the_wish(wish: str, accepted: bool) -> None:
    result = addressed(PROPOSED, None, order_text([], wish))
    assert (result is not None) is accepted


def test_a_mail_from_the_form_keeps_its_addresses() -> None:
    assert addressed(PROPOSED, None, "Neue Mail aus dem Formular: Termin") == PROPOSED
