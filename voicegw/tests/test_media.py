import asyncio
import json

import numpy as np
from pipecat.frames.frames import InputAudioRawFrame, InterruptionFrame, OutputAudioRawFrame

from voicegw.media import AsteriskMediaSerializer, is_audible


def _tone(samples: int, amplitude: int = 3000) -> bytes:
    wave = amplitude * np.sin(np.arange(samples) * 2 * np.pi * 440 / 8000)
    return wave.astype("<i2").tobytes()


def _out(audio: bytes) -> OutputAudioRawFrame:
    return OutputAudioRawFrame(audio=audio, sample_rate=8000, num_channels=1)


def test_audibility() -> None:
    assert not is_audible(b"")
    assert not is_audible(bytes(640))
    assert is_audible(_tone(160))


def test_media_start_sets_the_frame_size_and_audio_comes_in() -> None:
    events: list[dict[str, object]] = []
    serializer = AsteriskMediaSerializer(sample_rate=8000, on_event=events.append)
    start = {"event": "MEDIA_START", "format": "slin", "optimal_frame_size": 320, "ptime": 20}
    assert asyncio.run(serializer.deserialize(json.dumps(start))) is None
    assert serializer.frame_bytes == 320
    assert events == [start]
    frame = asyncio.run(serializer.deserialize(bytes(320)))
    assert isinstance(frame, InputAudioRawFrame)
    assert (frame.sample_rate, frame.num_channels, len(frame.audio)) == (8000, 1, 320)
    assert asyncio.run(serializer.deserialize("not json")) is None


def test_audio_goes_out_in_whole_frames() -> None:
    serializer = AsteriskMediaSerializer(sample_rate=8000)
    assert asyncio.run(serializer.serialize(_out(bytes(200)))) is None
    sent = asyncio.run(serializer.serialize(_out(bytes(500))))
    assert sent == bytes(640)  # 200 + 500 = 700: two frames of 320, 60 bytes wait


def test_the_first_audible_frame_is_reported_once() -> None:
    heard: list[bool] = []
    serializer = AsteriskMediaSerializer(sample_rate=8000, on_audible=lambda: heard.append(True))
    serializer.arm_audible()
    asyncio.run(serializer.serialize(_out(bytes(320))))
    assert heard == []
    asyncio.run(serializer.serialize(_out(_tone(160))))
    asyncio.run(serializer.serialize(_out(_tone(160))))
    assert heard == [True]


def test_an_interruption_flushes_asterisks_queue() -> None:
    flushed: list[bool] = []
    serializer = AsteriskMediaSerializer(sample_rate=8000, on_flushed=lambda: flushed.append(True))
    asyncio.run(serializer.serialize(_out(bytes(100))))
    message = asyncio.run(serializer.serialize(InterruptionFrame()))
    assert message == '{"command": "FLUSH_MEDIA"}'
    assert flushed == [True]
    assert asyncio.run(serializer.serialize(_out(bytes(300)))) is None  # the 100 bytes are gone
