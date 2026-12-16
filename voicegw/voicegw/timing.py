"""The measurement log of the prototype (decision 0065): times only, never text or numbers.

One JSON line per event on the logger "voicegw.timing". Times are milliseconds since the start of
the call, from a monotonic clock. Fields are a fixed allowlist; anything else is refused, so a
transcript or a caller's number cannot slip in by mistake.
"""

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Final, Literal

log = logging.getLogger("voicegw.timing")

TurnMark = Literal[
    "speech_end", "turn_end", "transcript", "api_sent", "api_reply", "tts_first_audio",
    "first_audible",
]  # fmt: skip
TurnKind = Literal["speech", "dtmf", "timeout"]
Codec = Literal["alaw", "ulaw", "slin16", "g722", "other"]

# Marks of a turn, in their usual order.
TURN_MARKS: Final[tuple[TurnMark, ...]] = (
    # The last voiced audio of the caller, as the voice activity detection saw it.
    "speech_end",
    # The end of the caller's turn, after Smart Turn.
    "turn_end",
    # The final transcript of the turn.
    "transcript",
    "api_sent",
    "api_reply",
    # The first audio of the speech synthesis for the reply.
    "tts_first_audio",
    # The first audible frame of the reply, sent to Asterisk.
    "first_audible",
)


class TurnLog:
    """The times of one call. Not thread-safe; one call is handled by one task."""

    def __init__(
        self,
        session_id: str,
        *,
        emit: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session_id = session_id
        self._emit = emit or log.info
        self._clock = clock
        self._now = now
        self._start = clock()
        self._turn = 0
        self._marks: dict[str, int] = {}
        self._fallback = False
        self._answer: bool | None = None

    def _ms(self) -> int:
        return round((self._clock() - self._start) * 1000)

    def _write(self, record: dict[str, object]) -> None:
        self._emit(json.dumps({"session": self._session_id, **record}, separators=(",", ":")))

    def call_started(self, *, codec: Codec, sample_rate: int) -> None:
        self._write(
            {
                "event": "call_start",
                "at": self._now().isoformat(timespec="seconds"),
                "codec": codec,
                "rate": sample_rate,
            }
        )

    def mark(self, name: TurnMark, *, ago: float = 0.0) -> None:
        """The first time of a mark in the current turn counts. `ago`: the event happened that
        many seconds before now, as with the end of speech that the VAD reports late."""
        if name not in TURN_MARKS:
            msg = f"unknown mark {name}"
            raise ValueError(msg)
        self._marks.setdefault(name, self._ms() - round(ago * 1000))

    def api_replied(self, *, answer: bool) -> None:
        """api's reply arrived. `answer`: its first speech may be interrupted, which api allows
        only for the answer of the agent, not for its fixed lines (announcement, hold lines)."""
        self.mark("api_reply")
        if self._answer is None:
            self._answer = answer

    def fallback_used(self) -> None:
        self._fallback = True

    def end_turn(self, kind: TurnKind) -> None:
        """Write the turn and start the next; a turn without marks is not written."""
        if self._marks:
            self._turn += 1
            self._write(
                {
                    "event": "turn",
                    "turn": self._turn,
                    "kind": kind,
                    "answer": bool(self._answer),
                    "fallback_tts": self._fallback,
                    **{name: self._marks[name] for name in TURN_MARKS if name in self._marks},
                }
            )
        self._marks = {}
        self._fallback = False
        self._answer = None

    def barge_in(self, *, bot_started_ms: int, speech_start_ms: int, flushed_ms: int) -> None:
        """The caller spoke into the reply: when the reply began, the caller began, the output
        stopped."""
        self._write(
            {
                "event": "barge_in",
                "bot_started": bot_started_ms,
                "speech_start": speech_start_ms,
                "flushed": flushed_ms,
            }
        )

    def now_ms(self) -> int:
        return self._ms()

    def call_ended(self) -> None:
        self._write({"event": "call_end", "duration": self._ms()})
