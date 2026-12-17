"""Entry point of voicegw: listens to the events of its Stasis application and runs the calls.

    python -m voicegw.main

Logs carry ids, event types and times, never what anybody said or a caller's number. Pipecat logs
through loguru; it is set to warnings only, because its debug lines contain transcripts.
"""

import asyncio
import logging
import sys
from typing import Any, Final

import aiohttp
from loguru import logger

from voicegw.api import ApiClient
from voicegw.ari import Ari, AriError
from voicegw.call import Call
from voicegw.config import Config, ConfigError, read_secret
from voicegw.pipeline import VoiceConfig

log = logging.getLogger("voicegw")
RECONNECT_SECONDS: Final = 3.0


class Dispatcher:
    """Routes the events of the Stasis application to the calls."""

    def __init__(self, *, ari: Ari, api: ApiClient, config: Config, voice: VoiceConfig) -> None:
        self._ari = ari
        self._api = api
        self._config = config
        self._voice = voice
        self._by_caller: dict[str, Call] = {}
        self._by_handover: dict[str, Call] = {}
        self._by_media: dict[str, Call] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    async def handle(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        channel = event.get("channel") or {}
        channel_id = str(channel.get("id") or "")
        if kind == "StasisStart":
            await self._stasis_start(channel, list(event.get("args") or []))
        elif kind == "ChannelDtmfReceived" and channel_id in self._by_caller:
            self._by_caller[channel_id].dtmf(str(event.get("digit") or ""))
        elif kind in {"StasisEnd", "ChannelDestroyed"}:
            if (call := self._by_caller.pop(channel_id, None)) is not None:
                self._by_handover.pop(call.handover_id, None)
                self._by_media.pop(call.media_id, None)
                call.caller_gone()
            elif (call := self._by_handover.pop(channel_id, None)) is not None:
                call.handover_gone()

    async def _stasis_start(self, channel: dict[str, Any], args: list[str]) -> None:
        channel_id = str(channel.get("id") or "")
        if args[:1] == ["incoming"]:
            if len(self._by_caller) >= self._config.max_calls:
                log.warning("call refused: limit of %d calls reached", self._config.max_calls)
                await self._ari.hangup(channel_id)
                return
            call = Call(
                channel, ari=self._ari, api=self._api, config=self._config, voice=self._voice
            )
            self._by_caller[call.caller_id] = call
            self._by_handover[call.handover_id] = call
            self._by_media[call.media_id] = call
            task = asyncio.create_task(call.run())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        elif (
            args[:1] == ["handover"] and (handover := self._by_handover.get(channel_id)) is not None
        ):
            handover.handover_started()
        elif (media := self._by_media.pop(channel_id, None)) is not None:
            # The media channel enters once voicegw has connected to it.
            media.media_ready()


def _logging() -> None:
    logging.basicConfig(
        level=logging.INFO, stream=sys.stdout, format="%(levelname)s %(name)s %(message)s"
    )
    for noisy in ("aiobotocore", "botocore", "websockets", "aiohttp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logger.remove()
    logger.add(sys.stderr, level="WARNING")


async def serve(config: Config) -> None:
    voice = VoiceConfig(
        elevenlabs_api_key=read_secret(config.elevenlabs_key_file),
        elevenlabs_voice_id=config.elevenlabs_voice_id,
        elevenlabs_model=config.elevenlabs_model,
        polly_voice=config.polly_voice,
        force_elevenlabs_failure=config.force_elevenlabs_failure,
    )
    async with aiohttp.ClientSession() as http:
        ari = Ari(
            http,
            config.ari_url,
            config.ari_user,
            read_secret(config.ari_password_file),
            config.ari_app,
        )
        api = ApiClient(
            http, config.api_url, config.api_token_file, timeout_seconds=config.api_timeout_seconds
        )
        dispatcher = Dispatcher(ari=ari, api=api, config=config, voice=voice)
        while True:
            try:
                log.info("listening to the Stasis application %s", config.ari_app)
                async for event in ari.events():
                    await dispatcher.handle(event)
            except (AriError, aiohttp.ClientError) as exc:
                log.warning("ARI connection lost error=%s", type(exc).__name__)
            await asyncio.sleep(RECONNECT_SECONDS)


def main() -> int:
    _logging()
    try:
        config = Config.from_env()
        asyncio.run(serve(config))
    except ConfigError as exc:
        log.error("voicegw does not start: %s", exc)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
