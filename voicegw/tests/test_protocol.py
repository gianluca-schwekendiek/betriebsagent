import pytest

from voicegw.protocol import (
    Hangup,
    InvalidActionError,
    Speak,
    Transfer,
    assistant_speech_ended,
    dtmf_received,
    new_session_id,
    parse_actions,
    session_end,
    session_start,
    user_input_timeout,
    user_speak,
)

SID = "0123456789abcdef0123456789abcdef"


def test_events_have_the_shape_api_parses() -> None:
    start = session_start(SID, caller="7001", callee="7000")
    assert start == {
        "type": "session_start",
        "session": {
            "id": SID,
            "direction": "in",
            "from_phone_number": "7001",
            "to_phone_number": "7000",
        },
    }
    again = session_start(SID, caller="7001", callee="7000", transfer_failed_reason="busy")
    assert again["transfer_failed_reason"] == "busy"
    assert user_speak(SID, "Ja", barged_in=False) == {
        "type": "user_speak",
        "session": {"id": SID},
        "text": "Ja",
        "barged_in": False,
    }
    assert dtmf_received(SID, "1")["digit"] == "1"
    for event in (user_input_timeout(SID), assistant_speech_ended(SID), session_end(SID)):
        assert event["session"] == {"id": SID}


def test_session_ids_are_random_and_valid() -> None:
    first, second = new_session_id(), new_session_id()
    assert first != second
    session_start(first, caller="", callee="")


@pytest.mark.parametrize("bad", ["", "a b", "x" * 65, "1;2"])
def test_invalid_session_id_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="session id"):
        session_end(bad)


def test_actions_in_order() -> None:
    payload = [
        {"type": "configure_transcription", "session_id": SID, "provider": "X"},
        {
            "type": "speak",
            "session_id": SID,
            "text": "Hallo",
            "tts": {"provider": "kugelaudio"},
            "barge_in": {"strategy": "minimum_characters"},
            "user_input_timeout_seconds": 10,
        },
        {"type": "speak", "session_id": SID, "text": "Moment", "barge_in": {"strategy": "none"}},
        {"type": "transfer", "session_id": SID, "target_phone_number": "7000", "timeout": 30},
        {"type": "hangup", "session_id": SID},
    ]
    assert parse_actions(payload, SID) == [
        Speak(text="Hallo", interruptible=True, input_timeout_seconds=10.0),
        Speak(text="Moment", interruptible=False, input_timeout_seconds=None),
        Transfer(target="7000"),
        Hangup(),
    ]


def test_unknown_actions_are_skipped() -> None:
    assert parse_actions([{"type": "audio", "session_id": SID}], SID) == []


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "hangup"},
        [{"type": "hangup", "session_id": "other"}],
        [{"type": "speak", "session_id": SID}],
        [{"type": "transfer", "session_id": SID}],
        ["hangup"],
    ],
)
def test_invalid_actions_are_refused(payload: object) -> None:
    with pytest.raises(InvalidActionError):
        parse_actions(payload, SID)
