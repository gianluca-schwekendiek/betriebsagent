"""Phone (decision 0038): consent, the caller's number, spoken text and events."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from app.channels.phone import (
    InvalidPhoneEventError,
    announcement,
    caller_hmac,
    consent_of,
    consent_of_digit,
    parse_event,
    token_matches,
)
from app.channels.speech import ANSWERED, HANDED_OVER, SPEECH_MAX, phone_reply_for, to_speech
from app.core.settings import Settings
from app.workflows.interface import CaseInfo, CaseSource

pytestmark = pytest.mark.anyio

KEY = b"test-hmac-key"

# ----- consent ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ja", "yes"),
        ("ja.", "yes"),
        ("Ja, gerne.", "yes"),
        ("Ja, ich habe eine Frage zu meiner Lieferung", "yes"),
        ("Okay", "yes"),
        ("Einverstanden", "yes"),
        ("Ja, warum nicht", "yes"),
        ("Nein", "no"),
        ("Nein danke", "no"),
        ("nicht einverstanden", "no"),
        ("Lieber nicht", "no"),
        # Any "not" without a clear yes in front: no consent, nothing is stored.
        ("Ja, aber nicht speichern", "no"),
        ("Ja, aber speichern Sie bitte nichts.", "no"),
        ("Ja, auf keinen Fall speichern", "unclear"),
        ("Ja, aber gerne", "unclear"),
        ("Keinesfalls", "no"),
        ("Vielleicht", "unclear"),
        ("Was speichern Sie denn?", "unclear"),
        ("Ja?", "unclear"),
        ("Ich möchte wissen, wie lange die Lieferung dauert und ob das klar ist", "unclear"),
        ("", "unclear"),
    ],
)
def test_consent_is_decided_by_the_code(text: str, expected: str) -> None:
    assert consent_of(text) == expected


def test_keys_one_and_two_are_yes_and_no() -> None:
    assert [consent_of_digit(d) for d in ("1", "2", "0", "#", "")] == [
        "yes",
        "no",
        "unclear",
        "unclear",
        "unclear",
    ]


# ----- the caller's number ------------------------------------------------------------------


def test_the_number_is_only_stored_as_an_hmac() -> None:
    value = caller_hmac(KEY, "4930123456789")
    assert value is not None
    assert len(value) == 64
    assert "4930123456789" not in value
    # The same number in another notation gives the same value, so export and deletion find it.
    for notation in (
        "+49 30 123456789",
        "030 123456789",
        "0049 30 123456789",
        "+49 (0)30 123456789",
    ):
        assert caller_hmac(KEY, notation) == value, notation
    assert caller_hmac(b"other-key", "4930123456789") != value
    assert caller_hmac(KEY, "4930123456780") != value


@pytest.mark.parametrize("number", ["", "anonymous", "unknown", "12"])
def test_suppressed_numbers_have_no_hmac(number: str) -> None:
    assert caller_hmac(KEY, number) is None


def test_the_token_is_compared_as_a_whole() -> None:
    assert token_matches("abc", "abc")
    assert not token_matches("abc", "abcd")
    assert not token_matches("abc", "")
    assert not token_matches("abc", None)


# ----- announcement and spoken text ---------------------------------------------------------


def test_the_announcement_keeps_the_order_of_claude_md() -> None:
    settings = Settings(
        phone_company_name="Testfirma", phone_privacy_reference="Datenschutz steht im Netz."
    )
    text = announcement(settings)
    # Greeting, AI notice, privacy notice, consent question.
    parts = ("Guten Tag, hier ist Testfirma", "KI-Assistenten", "Datenschutz", "einverstanden?")
    positions = [text.index(part) for part in parts]
    assert positions == sorted(positions)
    assert "ohne Tonaufnahme" in text


def test_spoken_text_has_no_labels_markdown_or_hidden_characters() -> None:
    model_text = (
        "## Lieferung\n**Drei Tage** dauert es [Q1].\n- Expressversand: `ein Tag` [Q2]\n"
        "Mehr unter [Seite](https://beispiel.test/x). \u200b\u202eTEXT\n```\ncode\n```"
    )
    spoken = to_speech(model_text)
    assert spoken == (
        "Lieferung Drei Tage dauert es. Expressversand: ein Tag Mehr unter Seite. TEXT code"
    )


def test_long_answers_are_cut_at_a_sentence() -> None:
    sentence = "Das ist ein Satz mit einigen Wörtern. "
    spoken = to_speech(sentence * 40)
    assert len(spoken) <= SPEECH_MAX
    assert spoken.endswith("Wörtern.")


def _case(status: str, code: str | None, **fields: Any) -> CaseInfo:
    return CaseInfo(
        id=uuid.uuid4(),
        area="support",
        status=status,  # type: ignore[arg-type]
        code=code,
        requested_by=uuid.uuid4(),
        request_text="Frage",
        answer_text=fields.get("answer_text"),
        model="scripted",
        created_at=datetime.now(UTC),
        closed_at=None,
        answer_sources=fields.get("answer_sources", ()),
        task="phone",
    )


def test_an_answer_is_spoken_with_the_title_of_its_source() -> None:
    source = CaseSource(
        label="Q1", source="files", external_id="x", title="Lieferbedingungen", heading="Dauer"
    )
    info = _case("completed", "answered", answer_text="Drei Tage [Q1].", answer_sources=(source,))
    reply = phone_reply_for(info, None)
    assert reply is not None
    assert reply.text == "Drei Tage. Quelle: Lieferbedingungen."
    assert reply.sources == [
        {"label": "Q1", "title": "Lieferbedingungen", "heading": "Dauer", "source": "files"}
    ]


@pytest.mark.parametrize(
    "answer",
    [
        "Drei Tage. Quelle: [Q1]",
        "Drei Tage (Quelle: [Q1]).",
        "Drei Tage [Q1], [Q2].",
        "Drei Tage. Quellen: [Q1] und [Q2]",
    ],
)
def test_the_source_is_named_once(answer: str) -> None:
    sources = tuple(
        CaseSource(label=f"Q{n}", source="files", external_id="x", title="Lieferung", heading="")
        for n in (1, 2)
    )
    info = _case("completed", "answered", answer_text=answer, answer_sources=sources)
    reply = phone_reply_for(info, None)
    assert reply is not None
    assert reply.text.count("Quelle") == 1
    assert reply.text.endswith("Quelle: Lieferung.")
    assert "[Q" not in reply.text


@pytest.mark.parametrize(
    ("status", "code", "kind", "text"),
    [
        ("waiting", "approval_requested", "proposal", ANSWERED),
        ("needs_human", "agent_handover", "handover", HANDED_OVER),
        ("needs_human", "daily_limit_reached", "handover", HANDED_OVER),
        ("needs_human", "unknown_source", "handover", HANDED_OVER),
    ],
)
def test_replies_to_callers_say_sie(status: str, code: str, kind: str, text: str) -> None:
    reply = phone_reply_for(_case(status, code), None)
    assert reply is not None
    assert (reply.kind, reply.text) == (kind, text)
    assert " du " not in f" {reply.text.lower()} "


def test_nothing_is_said_while_the_agent_works() -> None:
    assert phone_reply_for(_case("new", None), None) is None


# ----- events -------------------------------------------------------------------------------


def test_events_tolerate_unknown_fields() -> None:
    event = parse_event(
        {
            "type": "user_speak",
            "text": "Hallo",
            "barged_in": True,
            "future_field": {"x": 1},
            "session": {"id": "6f1c-AB", "account_id": "a", "phone_number": "49211"},
        }
    )
    assert (event.type, event.session_id, event.text, event.caller) == (
        "user_speak",
        "6f1c-AB",
        "Hallo",
        "",
    )


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {"type": "user_speak"},
        {"type": "user_speak", "session": {}},
        {"type": "user_speak", "session": {"id": "../etc"}},
        {"type": "user_speak", "session": {"id": "x" * 65}},
        {"type": 1, "session": {"id": "abc"}},
    ],
    ids=str,
)
def test_anything_else_is_refused(payload: object) -> None:
    with pytest.raises(InvalidPhoneEventError):
        parse_event(payload)
