"""Settings of voicegw from the environment; secrets from files in mounted volumes."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

# Transcribe and Polly run only in Frankfurt (decision 0065); there is no setting for it.
REGION: Final = "eu-central-1"


class ConfigError(Exception):
    """A setting is missing or invalid; voicegw does not start."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Config:
    api_url: str
    api_token_file: Path
    api_timeout_seconds: float
    ari_url: str
    ari_user: str
    ari_password_file: Path
    ari_app: str
    media_url: str
    elevenlabs_key_file: Path
    elevenlabs_voice_id: str
    elevenlabs_model: str
    polly_voice: str
    handover_extension: str
    max_calls: int
    force_elevenlabs_failure: bool

    @staticmethod
    def from_env(env: Mapping[str, str] | None = None) -> Config:
        values = os.environ if env is None else env

        def get(name: str, default: str | None = None) -> str:
            value = values.get(name, default)
            if value is None or not value.strip():
                msg = f"{name} is not set"
                raise ConfigError(msg)
            return value.strip()

        handover = get("VOICEGW_HANDOVER_EXTENSION")
        if not handover.isdigit():
            msg = "VOICEGW_HANDOVER_EXTENSION must be digits"
            raise ConfigError(msg)
        try:
            max_calls = int(get("VOICEGW_MAX_CALLS", "1"))
            timeout = float(get("VOICEGW_API_TIMEOUT_SECONDS", "6"))
        except ValueError as exc:
            msg = "VOICEGW_MAX_CALLS and VOICEGW_API_TIMEOUT_SECONDS must be numbers"
            raise ConfigError(msg) from exc
        if max_calls < 1:
            msg = "VOICEGW_MAX_CALLS must be at least 1"
            raise ConfigError(msg)
        return Config(
            api_url=get("VOICEGW_API_URL", "http://api:8000/api/phone/sipgate"),
            api_token_file=Path(
                get("VOICEGW_API_TOKEN_FILE", "/run/sipgate-secrets/sipgate_webhook_token")
            ),
            api_timeout_seconds=timeout,
            ari_url=get("VOICEGW_ARI_URL", "http://pbx:8088"),
            ari_user=get("VOICEGW_ARI_USER", "voicegw"),
            ari_password_file=Path(
                get("VOICEGW_ARI_PASSWORD_FILE", "/run/voice-secrets/ari_password")
            ),
            ari_app=get("VOICEGW_ARI_APP", "voicegw"),
            media_url=get("VOICEGW_MEDIA_URL", "ws://pbx:8088/media"),
            elevenlabs_key_file=Path(
                get("VOICEGW_ELEVENLABS_KEY_FILE", "/run/voice-secrets/elevenlabs_api_key")
            ),
            elevenlabs_voice_id=get("ELEVENLABS_VOICE_ID"),
            elevenlabs_model=get("ELEVENLABS_MODEL", "eleven_flash_v2_5"),
            polly_voice=get("POLLY_VOICE", "Vicki"),
            handover_extension=handover,
            max_calls=max_calls,
            force_elevenlabs_failure=values.get("VOICEGW_FORCE_ELEVENLABS_FAILURE", "") == "1",
        )


def read_secret(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        msg = f"secret {path.name} is missing"
        raise ConfigError(msg) from exc
    if not value:
        msg = f"secret {path.name} is empty"
        raise ConfigError(msg)
    return value
