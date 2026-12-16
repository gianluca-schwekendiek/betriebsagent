import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame

from voicegw.pipeline import CallVoice, Events, SpeechPolicy, VoiceConfig
from voicegw.timing import TurnLog

SID = "0123456789abcdef0123456789abcdef"
CONFIG = VoiceConfig(
    elevenlabs_api_key="test-key",
    elevenlabs_voice_id="voice",
    elevenlabs_model="eleven_flash_v2_5",
    polly_voice="Vicki",
)


def test_the_speech_policy_mutes_only_fixed_lines() -> None:
    async def go() -> list[bool]:
        policy = SpeechPolicy()
        results = [await policy.process_frame(BotStartedSpeakingFrame())]
        policy.interruptible = False
        results.append(await policy.process_frame(BotStartedSpeakingFrame()))
        results.append(await policy.process_frame(BotStoppedSpeakingFrame()))
        return results

    assert asyncio.run(go()) == [False, True, False]


def test_the_pipeline_of_a_call_can_be_built_without_network() -> None:
    """Silero VAD and Smart Turn load from the package; no service connects before the start."""
    posted: list[Callable[[], Coroutine[Any, Any, None]]] = []
    voice = CallVoice(
        "ws://pbx:8088/media/c-1",
        config=CONFIG,
        turn_log=TurnLog(SID, emit=lambda _line: None),
        events=Events(),
        post=posted.append,
    )
    assert voice.policy.interruptible
    assert voice.serializer.frame_bytes == 320
    assert posted == []
