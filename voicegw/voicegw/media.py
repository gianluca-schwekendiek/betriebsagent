"""The audio of a call between Asterisk's chan_websocket and a Pipecat pipeline.

chan_websocket (docs.asterisk.org/Configuration/Channel-Drivers/WebSocket/) sends and takes raw
audio in BINARY frames and control messages as JSON in TEXT frames. voicegw connects to
/media/<connection id> on Asterisk's HTTP server with the subprotocol "media", as Asterisk's own
examples do. Audio sent to Asterisk must come in whole multiples of `optimal_frame_size`; a
barge-in sends FLUSH_MEDIA so that queued speech is dropped.

Audio is never written anywhere: frames go from the socket to the pipeline and back.
"""

import json
import logging
from collections.abc import Callable
from typing import Any, Final

import numpy as np
from loguru import logger
from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.serializers.base_serializer import FrameSerializer
from pipecat.transports.websocket.client import (
    WebsocketClientCallbacks,
    WebsocketClientOutputTransport,
    WebsocketClientParams,
    WebsocketClientSession,
    WebsocketClientTransport,
)
from pipecat.utils.shared import acquires
from websockets.asyncio.client import connect as websocket_connect
from websockets.typing import Subprotocol

log = logging.getLogger("voicegw.media")

# 20 ms of 16-bit mono audio at 8 kHz, until MEDIA_START tells the real size.
DEFAULT_FRAME_BYTES: Final = 320
# Root mean square of 16-bit samples above which audio counts as audible (about -40 dBFS).
AUDIBLE_RMS: Final = 300.0


def is_audible(audio: bytes) -> bool:
    samples = np.frombuffer(audio[: len(audio) - len(audio) % 2], dtype="<i2")
    if samples.size == 0:
        return False
    return float(np.sqrt(np.mean(samples.astype(np.float64) ** 2))) >= AUDIBLE_RMS


class AsteriskMediaSerializer(FrameSerializer):
    """Frames to chan_websocket messages and back, for signed linear audio ("slin")."""

    def __init__(
        self,
        *,
        sample_rate: int,
        on_audible: Callable[[], None] = lambda: None,
        on_flushed: Callable[[], None] = lambda: None,
        on_event: Callable[[dict[str, Any]], None] = lambda _event: None,
    ) -> None:
        super().__init__()
        self._rate = sample_rate
        self._on_audible = on_audible
        self._on_flushed = on_flushed
        self._on_event = on_event
        self._armed = False
        self._pending = b""
        self.frame_bytes = DEFAULT_FRAME_BYTES

    def arm_audible(self) -> None:
        """Report the next audible frame that goes to Asterisk (once)."""
        self._armed = True

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, OutputAudioRawFrame):
            data = self._pending + frame.audio
            whole = len(data) - len(data) % self.frame_bytes
            self._pending = data[whole:]
            if not whole:
                return None
            chunk = data[:whole]
            if self._armed and is_audible(chunk):
                self._armed = False
                self._on_audible()
            return chunk
        if isinstance(frame, InterruptionFrame):
            self._pending = b""
            self._on_flushed()
            return json.dumps({"command": "FLUSH_MEDIA"})
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, bytes):
            return InputAudioRawFrame(audio=data, sample_rate=self._rate, num_channels=1)
        try:
            event = json.loads(data)
        except ValueError:
            return None
        if not isinstance(event, dict):
            return None
        if event.get("event") == "MEDIA_START":
            size = event.get("optimal_frame_size")
            if isinstance(size, int) and size > 0:
                self.frame_bytes = size
        self._on_event(event)
        return None


class _MediaSession(WebsocketClientSession):
    """Pipecat's websocket client session, connecting with the subprotocol "media"."""

    @acquires("connection")
    async def connect(self) -> None:
        try:
            self._websocket = await websocket_connect(
                uri=self._uri, open_timeout=10, subprotocols=[Subprotocol("media")]
            )
            self._client_task = self.task_manager.create_task(
                self._client_task_handler(),  # type: ignore[no-untyped-call]
                f"{self._transport_name}::media",
            )
            await self._callbacks.on_connected(self._websocket)
        except TimeoutError:
            logger.error("timeout connecting to the media websocket")


class _MediaOutput(WebsocketClientOutputTransport):
    """Also hands interruptions to the serializer, which turns them into FLUSH_MEDIA."""

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InterruptionFrame):
            await self._write_frame(frame)


class AsteriskMediaTransport(WebsocketClientTransport):
    """The audio of one call: input and output over one chan_websocket connection."""

    def __init__(self, uri: str, params: WebsocketClientParams) -> None:
        super().__init__(uri, params)
        callbacks = WebsocketClientCallbacks(
            on_connected=self._on_connected,
            on_disconnected=self._on_disconnected,
            on_message=self._on_message,
        )
        self._session = _MediaSession(uri, self._params, callbacks, self.name)

    def output(self) -> WebsocketClientOutputTransport:
        if not self._output:
            self._output = _MediaOutput(self, self._session, self._params)
        return self._output
