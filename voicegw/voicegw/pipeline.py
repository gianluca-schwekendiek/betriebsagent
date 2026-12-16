"""The Pipecat pipeline of one call (decision 0065).

    Asterisk audio → Transcribe → user turns (Silero VAD, Smart Turn) → bridge to api
                   → ElevenLabs, Polly if ElevenLabs fails → Asterisk audio

There is no language model here: the bridge hands each complete sentence to the call's event
queue, and api's answers come back as text to speak. Speech services run only in eu-central-1
(Transcribe, Polly) and at ElevenLabs. Nothing in this module writes audio or text to a log.
"""

import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Final

from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterruptionFrame,
    LLMContextFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.service_switcher import ServiceSwitcher, ServiceSwitcherStrategyFailover
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.aws.stt import AWSTranscribeSTTService
from pipecat.services.aws.tts import AWSPollyTTSService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.transcriptions.language import Language
from pipecat.transports.websocket.client import WebsocketClientParams
from pipecat.turns.user_mute.always_user_mute_strategy import AlwaysUserMuteStrategy
from pipecat.turns.user_stop.turn_analyzer_user_turn_stop_strategy import (
    TurnAnalyzerUserTurnStopStrategy,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies

from voicegw.media import AsteriskMediaSerializer, AsteriskMediaTransport
from voicegw.timing import TurnLog

log = logging.getLogger("voicegw.pipeline")

SAMPLE_RATE: Final = 8000
REGION: Final = "eu-central-1"
VAD_START_SECS: Final = 0.2
VAD_STOP_SECS: Final = 0.2

# Work for the call's event queue; the pipeline never waits for api itself.
Post = Callable[[Callable[[], Coroutine[Any, Any, None]]], None]


@dataclass(frozen=True, slots=True, kw_only=True)
class VoiceConfig:
    elevenlabs_api_key: str
    elevenlabs_voice_id: str
    elevenlabs_model: str
    polly_voice: str
    # For the measurement call with a failure of ElevenLabs (call sheet, "fault").
    force_elevenlabs_failure: bool = False


class SpeechPolicy(AlwaysUserMuteStrategy):
    """The caller can speak into the agent's speech only where api allows it (barge_in)."""

    def __init__(self) -> None:
        super().__init__()  # type: ignore[no-untyped-call]
        self.interruptible = True

    async def process_frame(self, frame: Frame) -> bool:
        speaking = await super().process_frame(frame)
        return speaking and not self.interruptible


class Events:
    """What the pipeline tells the call; set by the call before the pipeline starts."""

    def __init__(self) -> None:
        self.user_started: Callable[[], Coroutine[Any, Any, None]] | None = None
        self.user_turn: Callable[[str, bool], Coroutine[Any, Any, None]] | None = None
        self.speech_finished: Callable[[], Coroutine[Any, Any, None]] | None = None
        self.speech_interrupted: Callable[[], Coroutine[Any, Any, None]] | None = None


class TimingObserver(BaseObserver):
    """Marks the times of a turn from the frames that pass; reads no content."""

    def __init__(self, turn_log: TurnLog) -> None:
        super().__init__()
        self._log = turn_log
        self.speech_start_ms = 0
        self.bot_started_ms = 0
        self.awaiting_tts = False

    async def on_push_frame(self, data: FramePushed) -> None:
        if not data.first_push:
            return
        frame = data.frame
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self.speech_start_ms = self._log.now_ms() - round(VAD_START_SECS * 1000)
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self._log.mark("speech_end", ago=VAD_STOP_SECS)
        elif isinstance(frame, TranscriptionFrame):
            self._log.mark("transcript")
        elif isinstance(frame, TTSAudioRawFrame) and self.awaiting_tts:
            self.awaiting_tts = False
            self._log.mark("tts_first_audio")
        elif isinstance(frame, BotStartedSpeakingFrame):
            self.bot_started_ms = self._log.now_ms()


class ApiBridge(FrameProcessor):
    """Stands where a language model would: takes the context frame of a finished turn out of
    the pipeline and reports when the agent's speech ends or is interrupted."""

    def __init__(self, events: Events, post: Post) -> None:
        super().__init__()
        self._events = events
        self._post = post
        self._interrupted = False
        self.bot_speaking = False

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            return  # api answers, not a model
        if isinstance(frame, InterruptionFrame) and self.bot_speaking:
            self._interrupted = True
        elif isinstance(frame, BotStartedSpeakingFrame):
            self.bot_speaking, self._interrupted = True, False
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self.bot_speaking = False
            handler = (
                self._events.speech_interrupted
                if self._interrupted
                else self._events.speech_finished
            )
            if handler is not None:
                self._post(handler)
        await self.push_frame(frame, direction)


class CallVoice:
    """The pipeline of one call; implements the Voice of the call flow."""

    def __init__(
        self,
        media_url: str,
        *,
        config: VoiceConfig,
        turn_log: TurnLog,
        events: Events,
        post: Post,
    ) -> None:
        self._turn_log = turn_log
        self._observer = TimingObserver(turn_log)
        self.serializer = AsteriskMediaSerializer(
            sample_rate=SAMPLE_RATE,
            on_audible=lambda: turn_log.mark("first_audible"),
            on_flushed=self._flushed,
        )
        transport = AsteriskMediaTransport(
            media_url,
            WebsocketClientParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                audio_in_sample_rate=SAMPLE_RATE,
                audio_out_sample_rate=SAMPLE_RATE,
                audio_out_10ms_chunks=2,
                audio_out_auto_silence=False,
                add_wav_header=False,
                serializer=self.serializer,
            ),
        )
        stt = AWSTranscribeSTTService(
            region=REGION,
            sample_rate=SAMPLE_RATE,
            settings=AWSTranscribeSTTService.Settings(language=Language.DE_DE),
        )
        self.policy = SpeechPolicy()
        pair = LLMContextAggregatorPair(
            LLMContext(),
            user_params=LLMUserAggregatorParams(
                vad_analyzer=SileroVADAnalyzer(
                    sample_rate=SAMPLE_RATE,
                    params=VADParams(start_secs=VAD_START_SECS, stop_secs=VAD_STOP_SECS),
                ),
                user_turn_strategies=UserTurnStrategies(
                    stop=[
                        TurnAnalyzerUserTurnStopStrategy(turn_analyzer=LocalSmartTurnAnalyzerV3())
                    ]
                ),
                user_mute_strategies=[self.policy],
                empty_user_turn=None,
            ),
        )
        user = pair.user()
        self.bridge = ApiBridge(events, post)
        elevenlabs = ElevenLabsTTSService(
            api_key=config.elevenlabs_api_key,
            # A host that does not exist, for the measurement call with a failure.
            url="wss://elevenlabs.invalid"
            if config.force_elevenlabs_failure
            else "wss://api.elevenlabs.io",
            sample_rate=SAMPLE_RATE,
            settings=ElevenLabsTTSService.Settings(
                voice=config.elevenlabs_voice_id,
                model=config.elevenlabs_model,
                language=Language.DE,
            ),
        )
        polly = AWSPollyTTSService(
            region=REGION,
            sample_rate=SAMPLE_RATE,
            settings=AWSPollyTTSService.Settings(
                voice=config.polly_voice, engine="neural", language=Language.DE_DE
            ),
        )
        speech = ServiceSwitcher(
            services=[elevenlabs, polly], strategy_type=ServiceSwitcherStrategyFailover
        )

        async def _switched(_strategy: object, _service: object) -> None:
            turn_log.fallback_used()
            log.warning("speech output switched to the fallback")

        async def _started(_aggregator: object, _strategy: object) -> None:
            if events.user_started is not None:
                post(events.user_started)

        async def _stopped(_aggregator: object, _strategy: object, message: Any) -> None:
            turn_log.mark("turn_end")
            text = str(getattr(message, "content", "") or "")
            barged_in = self.bridge.bot_speaking
            handler = events.user_turn
            if handler is not None:
                post(lambda: handler(text, barged_in))

        speech.strategy.add_event_handler("on_service_switched", _switched)
        user.add_event_handler("on_user_turn_started", _started)
        user.add_event_handler("on_user_turn_stopped", _stopped)

        self.worker = PipelineWorker(
            Pipeline([transport.input(), stt, user, self.bridge, speech, transport.output()]),
            params=PipelineParams(
                audio_in_sample_rate=SAMPLE_RATE, audio_out_sample_rate=SAMPLE_RATE
            ),
            observers=[self._observer],
            idle_timeout_secs=None,
            enable_rtvi=False,
        )

    def _flushed(self) -> None:
        self._turn_log.barge_in(
            bot_started_ms=self._observer.bot_started_ms,
            speech_start_ms=self._observer.speech_start_ms,
            flushed_ms=self._turn_log.now_ms(),
        )

    async def speak(self, text: str, *, interruptible: bool) -> None:
        self.policy.interruptible = interruptible
        self.serializer.arm_audible()
        self._observer.awaiting_tts = True
        await self.worker.queue_frame(TTSSpeakFrame(text))

    async def stop(self) -> None:
        await self.worker.cancel(reason="call ended")
