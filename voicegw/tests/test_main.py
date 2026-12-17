import asyncio
from pathlib import Path
from typing import Any, ClassVar

import pytest

from voicegw import main as main_module
from voicegw.config import Config, ConfigError, read_secret
from voicegw.main import Dispatcher
from voicegw.pipeline import VoiceConfig

ENV = {"VOICEGW_HANDOVER_EXTENSION": "200", "ELEVENLABS_VOICE_ID": "voice"}


def test_config_defaults_and_checks() -> None:
    config = Config.from_env(ENV)
    assert config.api_url == "http://api:8000/api/phone/sipgate"
    assert config.ari_url == "http://pbx:8088"
    assert config.media_url == "ws://pbx:8088/media"
    assert (config.max_calls, config.handover_extension) == (1, "200")
    assert not config.force_elevenlabs_failure
    for broken in (
        {**ENV, "VOICEGW_HANDOVER_EXTENSION": "+49 30 1"},
        {**ENV, "VOICEGW_MAX_CALLS": "0"},
        {**ENV, "VOICEGW_MAX_CALLS": "many"},
        {"VOICEGW_HANDOVER_EXTENSION": "200"},
    ):
        with pytest.raises(ConfigError):
            Config.from_env(broken)


def test_secrets_must_exist_and_not_be_empty(tmp_path: Path) -> None:
    (tmp_path / "ok").write_text("value\n", encoding="utf-8")
    (tmp_path / "empty").write_text("\n", encoding="utf-8")
    assert read_secret(tmp_path / "ok") == "value"
    for name in ("empty", "missing"):
        with pytest.raises(ConfigError, match=name):
            read_secret(tmp_path / name)


class FakeCall:
    created: ClassVar[list[FakeCall]] = []

    def __init__(self, channel: dict[str, Any], **_kwargs: object) -> None:
        self.caller_id = str(channel["id"])
        self.handover_id = f"{self.caller_id}-handover"
        self.media_id = f"{self.caller_id}-media"
        self.events: list[str] = []
        FakeCall.created.append(self)

    async def run(self) -> None:
        self.events.append("run")

    def media_ready(self) -> None:
        self.events.append("media ready")

    def dtmf(self, digit: str) -> None:
        self.events.append(f"dtmf {digit}")

    def handover_started(self) -> None:
        self.events.append("handover started")

    def handover_gone(self) -> None:
        self.events.append("handover gone")

    def caller_gone(self) -> None:
        self.events.append("caller gone")


class FakeAri:
    def __init__(self) -> None:
        self.hung_up: list[str] = []

    async def hangup(self, channel_id: str) -> None:
        self.hung_up.append(channel_id)


def test_the_dispatcher_routes_events_and_keeps_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main_module, "Call", FakeCall)
    FakeCall.created = []
    ari = FakeAri()
    voice = VoiceConfig(
        elevenlabs_api_key="k", elevenlabs_voice_id="v", elevenlabs_model="m", polly_voice="p"
    )
    dispatcher = Dispatcher(
        ari=ari,  # type: ignore[arg-type]
        api=None,  # type: ignore[arg-type]
        config=Config.from_env(ENV),
        voice=voice,
    )

    async def go() -> None:
        await dispatcher.handle(
            {"type": "StasisStart", "args": ["incoming"], "channel": {"id": "c1"}}
        )
        await dispatcher.handle(
            {"type": "StasisStart", "args": ["incoming"], "channel": {"id": "c2"}}
        )
        await dispatcher.handle(
            {"type": "ChannelDtmfReceived", "digit": "1", "channel": {"id": "c1"}}
        )
        await dispatcher.handle(
            {"type": "StasisStart", "args": ["handover"], "channel": {"id": "c1-handover"}}
        )
        await dispatcher.handle({"type": "StasisStart", "args": [], "channel": {"id": "c1-media"}})
        await dispatcher.handle({"type": "StasisStart", "args": [], "channel": {"id": "other"}})
        await dispatcher.handle({"type": "StasisEnd", "channel": {"id": "c1-handover"}})
        await dispatcher.handle({"type": "StasisEnd", "channel": {"id": "c1"}})
        await dispatcher.handle({"type": "ChannelDestroyed", "channel": {"id": "c1"}})
        await asyncio.sleep(0)

    asyncio.run(go())
    assert len(FakeCall.created) == 1
    assert ari.hung_up == ["c2"]  # over the limit of one call
    events = FakeCall.created[0].events
    assert "run" in events
    assert [e for e in events if e != "run"] == [
        "dtmf 1",
        "handover started",
        "media ready",
        "handover gone",
        "caller gone",
    ]
