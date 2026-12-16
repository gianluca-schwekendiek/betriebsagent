"""The course of one call as sipgate Flow would run it: events to api, api's actions carried out.

api decides what is said; this class only keeps the protocol: one event at a time, actions in the
order api sent them, `assistant_speech_ended` after speech, `user_input_timeout` after silence,
`session_start` with `transfer_failed_reason` after a failed handover, `session_end` at the end.
Speech, telephony and api are behind small interfaces, so the course is testable without Asterisk
or Pipecat.
"""

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from typing import Literal, Protocol

from voicegw import protocol
from voicegw.api import ApiError
from voicegw.protocol import Action, Event, Hangup, Speak, Transfer
from voicegw.timing import TurnKind, TurnLog

log = logging.getLogger("voicegw.flow")

State = Literal["active", "transferring", "ended"]


class Api(Protocol):
    async def send(self, event: Event) -> list[Action]: ...


class Voice(Protocol):
    """Speaks; reports `speech_finished` or a barge-in back to the flow."""

    async def speak(self, text: str, *, interruptible: bool) -> None: ...

    async def stop(self) -> None: ...


class Telephony(Protocol):
    async def hang_up(self) -> None: ...

    async def hand_over(self) -> None:
        """Connect the caller with the handover extension; the result comes back as
        `handover_connected` or `handover_failed`."""
        ...


class CallFlow:
    def __init__(
        self,
        session_id: str,
        *,
        api: Api,
        voice: Voice,
        telephony: Telephony,
        turn_log: TurnLog,
        handover_target: str,
    ) -> None:
        self.session_id = session_id
        self._api = api
        self._voice = voice
        self._telephony = telephony
        self._log = turn_log
        self._handover_target = handover_target
        self.state: State = "active"
        self._lock = asyncio.Lock()
        self._speaking = 0
        self._after_speech: list[Action] = []
        self._input_timeout: float | None = None
        self._timer: asyncio.Task[None] | None = None
        self._kind: TurnKind = "speech"

    # ----- events from the call ------------------------------------------------------------

    async def start(self, *, caller: str, callee: str) -> None:
        await self._send(protocol.session_start(self.session_id, caller=caller, callee=callee))

    async def user_started(self) -> None:
        """The caller began to speak: the previous turn is over, silence no longer counts."""
        self._cancel_timer()
        self._log.end_turn(self._kind)
        self._kind = "speech"

    async def user_turn(self, text: str, *, barged_in: bool) -> None:
        """The caller's sentence is complete."""
        self._cancel_timer()
        if not text.strip():
            return
        self._kind = "speech"
        await self._send(protocol.user_speak(self.session_id, text, barged_in=barged_in))

    async def dtmf(self, digit: str) -> None:
        self._cancel_timer()
        self._log.end_turn(self._kind)
        self._kind = "dtmf"
        await self._send(protocol.dtmf_received(self.session_id, digit))

    async def speech_finished(self) -> None:
        """All queued speech has been played to its end."""
        self._speaking = 0
        if self.state != "active":
            return
        if self._after_speech:
            pending, self._after_speech = self._after_speech, []
            await self._run(pending)
            return
        timeout = self._input_timeout
        await self._send(protocol.assistant_speech_ended(self.session_id))
        if timeout is not None and self._speaking == 0 and self.state == "active":
            self._start_timer(timeout)

    async def speech_interrupted(self) -> None:
        """The caller spoke into interruptible speech; their sentence follows as user_turn."""
        self._speaking = 0
        self._after_speech = []

    async def handover_connected(self) -> None:
        await self._voice.stop()

    async def handover_failed(self, reason: str) -> None:
        if self.state != "transferring":
            return
        self.state = "active"
        log.info("handover failed session=%s reason=%s", self.session_id, reason[:32])
        await self._send(
            protocol.session_start(
                self.session_id, caller="", callee="", transfer_failed_reason=reason[:32]
            )
        )

    async def caller_gone(self) -> None:
        """The call is over, whoever ended it. api allows no action after this."""
        if self.state == "ended":
            return
        self.state = "ended"
        self._cancel_timer()
        self._log.end_turn(self._kind)
        try:
            async with self._lock:
                await self._api.send(protocol.session_end(self.session_id))
        except ApiError as exc:
            log.warning("session end not delivered session=%s error=%s", self.session_id, exc)
        await self._voice.stop()
        self._log.call_ended()

    # ----- api and its actions -------------------------------------------------------------

    async def _send(self, event: Event) -> None:
        if self.state == "ended":
            return
        async with self._lock:
            self._log.mark("api_sent")
            try:
                actions = await self._api.send(event)
            except ApiError as exc:
                log.error("api failed session=%s error=%s", self.session_id, exc)
                await self._end_call()
                return
            first = next((a for a in actions if isinstance(a, Speak)), None)
            if first is not None:
                self._log.api_replied(answer=first.interruptible)
        await self._run(actions)

    async def _run(self, actions: Sequence[Action]) -> None:
        """Speech is queued at once; a transfer or hangup waits until the speech before it has
        been played."""
        for index, action in enumerate(actions):
            if self.state != "active":
                return
            if isinstance(action, Speak):
                self._speaking += 1
                self._input_timeout = action.input_timeout_seconds
                await self._voice.speak(action.text, interruptible=action.interruptible)
            elif self._speaking:
                self._after_speech.extend(actions[index:])
                return
            elif isinstance(action, Transfer):
                await self._transfer(action)
            elif isinstance(action, Hangup):
                await self._end_call()

    async def _transfer(self, action: Transfer) -> None:
        if action.target != self._handover_target:
            # Only the configured handover extension may be dialled.
            await self._send(
                protocol.session_start(
                    self.session_id, caller="", callee="", transfer_failed_reason="not_allowed"
                )
            )
            return
        self.state = "transferring"
        await self._telephony.hand_over()

    async def _end_call(self) -> None:
        await self._telephony.hang_up()

    # ----- silence -------------------------------------------------------------------------

    def _start_timer(self, seconds: float) -> None:
        self._cancel_timer()
        self._timer = asyncio.create_task(self._silence(seconds))

    def _cancel_timer(self) -> None:
        if self._timer is not None and self._timer is not asyncio.current_task():
            self._timer.cancel()
        self._timer = None

    async def _silence(self, seconds: float) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.sleep(seconds)
            self._log.end_turn(self._kind)
            self._kind = "timeout"
            await self._send(protocol.user_input_timeout(self.session_id))
