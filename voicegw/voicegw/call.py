"""One call in Asterisk: the caller's channel, a media channel for the pipeline, one bridge.

The caller enters the Stasis application with the argument "incoming". voicegw answers, creates a
websocket media channel (chan_websocket, signed linear audio at 8 kHz), bridges both and runs the
pipeline on the media channel. A handover originates `Local/<extension>@handover`, which enters
the application with the argument "handover" and replaces the media channel in the bridge.

Work of a call runs one item at a time from a queue, so events reach api in order and the
pipeline never waits for api.
"""

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any, Final

from voicegw.ari import Ari, AriError
from voicegw.config import Config
from voicegw.flow import Api, CallFlow
from voicegw.pipeline import SAMPLE_RATE, CallVoice, Events, VoiceConfig
from voicegw.protocol import new_session_id
from voicegw.timing import Codec, TurnLog

log = logging.getLogger("voicegw.call")

Work = Callable[[], Coroutine[Any, Any, None]]
_CODECS: Final[dict[str, Codec]] = {"alaw": "alaw", "ulaw": "ulaw", "g722": "g722"}
MEDIA_TIMEOUT_SECONDS: Final = 5.0


class Call:
    def __init__(
        self,
        channel: dict[str, Any],
        *,
        ari: Ari,
        api: Api,
        config: Config,
        voice: VoiceConfig,
    ) -> None:
        self.session_id = new_session_id()
        self.caller_id = str(channel["id"])
        self.media_id = f"{self.session_id}-media"
        self.bridge_id = f"{self.session_id}-bridge"
        self.handover_id = f"{self.session_id}-handover"
        caller = channel.get("caller") or {}
        dialplan = channel.get("dialplan") or {}
        # Kept only in memory and handed to api, which stores no more than its HMAC.
        self._caller_number = str(caller.get("number") or "")
        self._callee = str(dialplan.get("exten") or "")
        self._ari = ari
        self._config = config
        self._voice_config = voice
        self._queue: asyncio.Queue[Work | None] = asyncio.Queue()
        self._voice: CallVoice | None = None
        self._pipeline: asyncio.Task[None] | None = None
        self._handover_connected = False
        self._media_joined = False
        self.turn_log = TurnLog(self.session_id)
        self.flow = CallFlow(
            self.session_id,
            api=api,
            voice=self,
            telephony=self,
            turn_log=self.turn_log,
            handover_target=config.handover_extension,
        )

    # ----- the queue ------------------------------------------------------------------------

    def post(self, work: Work) -> None:
        self._queue.put_nowait(work)

    async def run(self) -> None:
        """Set the call up, then carry out its work until it ends."""
        log.info("call started session=%s", self.session_id)
        watchdog: asyncio.Task[None] | None = None
        try:
            await self._set_up()
            watchdog = asyncio.create_task(self._media_watchdog())
            while (work := await self._queue.get()) is not None:
                try:
                    await work()
                except Exception as exc:  # one failed step must not leave the caller alone
                    log.error("call step failed session=%s error=%s", self.session_id, exc)
                    await self.hang_up()
        except AriError as exc:
            log.error("call setup failed session=%s error=%s", self.session_id, exc)
            await self.hang_up()
        finally:
            if watchdog is not None:
                watchdog.cancel()
            await self.flow.caller_gone()
            await self._tear_down()
            log.info("call ended session=%s", self.session_id)

    async def _set_up(self) -> None:
        await self._ari.answer(self.caller_id)
        await self._ari.create_bridge(self.bridge_id)
        connection = await self._ari.external_media(self.media_id, audio_format="slin")
        await self._ari.add_to_bridge(self.bridge_id, self.caller_id)
        codec = await self._ari.variable(self.caller_id, "CHANNEL(audionativeformat)")
        self.turn_log.call_started(codec=_CODECS.get(codec or "", "other"), sample_rate=SAMPLE_RATE)
        events = Events()
        events.user_started = self.flow.user_started
        events.user_turn = lambda text, barged_in: self.flow.user_turn(text, barged_in=barged_in)
        events.speech_finished = self.flow.speech_finished
        events.speech_interrupted = self.flow.speech_interrupted
        self._voice = CallVoice(
            f"{self._config.media_url}/{connection}",
            config=self._voice_config,
            turn_log=self.turn_log,
            events=events,
            post=self.post,
        )
        self._pipeline = asyncio.create_task(self._run_pipeline(self._voice))

    async def _media_watchdog(self) -> None:
        """Without a media connection there is nobody to speak to."""
        await asyncio.sleep(MEDIA_TIMEOUT_SECONDS)
        if not self._media_joined:
            log.error("no media connection session=%s", self.session_id)
            self.post(self.hang_up)

    async def _run_pipeline(self, voice: CallVoice) -> None:
        from pipecat.workers.runner import WorkerRunner  # noqa: PLC0415  # loads Pipecat late

        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(voice.worker)
        await runner.run()

    async def _tear_down(self) -> None:
        for channel in (self.media_id, self.handover_id, self.caller_id):
            try:
                await self._ari.hangup(channel)
            except AriError as exc:
                log.warning("hangup failed session=%s error=%s", self.session_id, exc)
        try:
            await self._ari.delete_bridge(self.bridge_id)
        except AriError as exc:
            log.warning("bridge not deleted session=%s error=%s", self.session_id, exc)
        if self._pipeline is not None:
            self._pipeline.cancel()

    # ----- Voice and Telephony of the call flow ----------------------------------------------

    async def speak(self, text: str, *, interruptible: bool) -> None:
        if self._voice is not None:
            await self._voice.speak(text, interruptible=interruptible)

    async def stop(self) -> None:
        if self._voice is not None:
            await self._voice.stop()

    async def hang_up(self) -> None:
        await self._ari.hangup(self.caller_id)

    async def hand_over(self) -> None:
        try:
            await self._ari.originate(
                self.handover_id,
                endpoint=f"Local/{self._config.handover_extension}@handover",
                app_args="handover",
            )
        except AriError:
            self.post(lambda: self.flow.handover_failed("originate_failed"))

    # ----- events from Asterisk --------------------------------------------------------------

    def media_ready(self) -> None:
        """The media channel is connected and in the application: bridge it, then the call
        begins. Before that, Asterisk refuses it in a bridge, and speech would be lost."""

        async def join() -> None:
            await self._ari.add_to_bridge(self.bridge_id, self.media_id)
            self._media_joined = True
            await self.flow.start(caller=self._caller_number, callee=self._callee)

        self.post(join)

    def dtmf(self, digit: str) -> None:
        if digit in set("0123456789*#"):
            self.post(lambda: self.flow.dtmf(digit))

    def handover_started(self) -> None:
        async def connect() -> None:
            self._handover_connected = True
            await self._ari.add_to_bridge(self.bridge_id, self.handover_id)
            await self._ari.hangup(self.media_id)
            await self.flow.handover_connected()

        self.post(connect)

    def handover_gone(self) -> None:
        """The handover leg ended: before it answered, the handover failed; after, the call is
        over."""
        if self._handover_connected:
            self.post(self.hang_up)
        else:
            self.post(lambda: self.flow.handover_failed("no_answer"))

    def caller_gone(self) -> None:
        self._queue.put_nowait(None)
