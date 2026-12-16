import json
from datetime import UTC, datetime

import pytest

from voicegw.timing import TURN_MARKS, TurnLog

SID = "0123456789abcdef0123456789abcdef"


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _log() -> tuple[TurnLog, Clock, list[dict[str, object]]]:
    clock, lines = Clock(), []
    turn_log = TurnLog(
        SID,
        emit=lambda line: lines.append(json.loads(line)),
        clock=clock,
        now=lambda: datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
    )
    return turn_log, clock, lines


def test_a_turn_holds_times_since_the_start_of_the_call() -> None:
    turn_log, clock, lines = _log()
    turn_log.call_started(codec="alaw", sample_rate=8000)
    for offset, mark in enumerate(TURN_MARKS[:4], start=1):
        clock.now = 100.0 + offset
        turn_log.mark(mark)
    clock.now = 105.5
    turn_log.api_replied(answer=True)
    turn_log.api_replied(answer=False)  # the first reply decides
    turn_log.mark("speech_end")  # the first time counts
    turn_log.end_turn("speech")
    turn_log.end_turn("speech")  # nothing to write
    assert lines == [
        {
            "session": SID,
            "event": "call_start",
            "at": "2026-12-17T10:00:00+00:00",
            "codec": "alaw",
            "rate": 8000,
        },
        {
            "session": SID,
            "event": "turn",
            "turn": 1,
            "kind": "speech",
            "answer": True,
            "fallback_tts": False,
            "speech_end": 1000,
            "turn_end": 2000,
            "transcript": 3000,
            "api_sent": 4000,
            "api_reply": 5500,
        },
    ]


def test_unknown_marks_are_refused() -> None:
    turn_log, _, _ = _log()
    with pytest.raises(ValueError, match="unknown mark"):
        turn_log.mark("caller_text")  # type: ignore[arg-type]


def test_lines_hold_no_free_text() -> None:
    """Every value is a number, a bool, the session or a fixed word: no transcript, no number."""
    turn_log, clock, lines = _log()
    turn_log.call_started(codec="g722", sample_rate=16000)
    turn_log.mark("speech_end")
    turn_log.fallback_used()
    turn_log.end_turn("dtmf")
    turn_log.barge_in(bot_started_ms=1, speech_start_ms=2, flushed_ms=3)
    clock.now = 160.0
    turn_log.call_ended()
    fixed = {"call_start", "turn", "barge_in", "call_end", "g722", "dtmf", SID}
    for line in lines:
        for key, value in line.items():
            if key == "at":
                continue
            assert isinstance(value, int | bool) or value in fixed, (key, value)
    assert lines[-1] == {"session": SID, "event": "call_end", "duration": 60000}
