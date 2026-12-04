"""Phone setup (decision 0038): settings, the webhook token and the Tailscale auth key."""

import importlib.util
import os
import stat
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import ValidationError

from app.core.settings import SecretNotFoundError, Settings

OPS = Path(__file__).resolve().parents[3] / "ops"
TS_KEY = "tskey-auth-kTEST-0123456789abcdef"

# ----- settings ---------------------------------------------------------------------------


def test_defaults_are_sipgate_hosted_voice_services_and_no_transfer() -> None:
    settings = Settings()
    assert (settings.phone_tts_provider, settings.phone_tts_voice) == ("kugelaudio", "963")
    assert (settings.phone_stt_provider, settings.phone_stt_language) == ("SIPGATE_QWEN", "de-DE")
    assert settings.phone_transfer_number == ""
    assert settings.phone_wait_seconds < 5  # sipgate waits about 5 s for the webhook


def test_empty_variables_from_compose_mean_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "PHONE_COMPANY_NAME",
        "PHONE_PRIVACY_REFERENCE",
        "PHONE_TTS_PROVIDER",
        "PHONE_TTS_VOICE",
        "PHONE_TTS_LANGUAGE",
        "PHONE_STT_PROVIDER",
        "PHONE_STT_LANGUAGE",
        "PHONE_TRANSFER_NUMBER",
        "PHONE_CALLER_ID_NAME",
        "PHONE_CALLER_ID_NUMBER",
    ):
        monkeypatch.setenv(name, "")
    settings = Settings()
    defaults = Settings.model_fields
    assert settings.phone_company_name == defaults["phone_company_name"].default
    assert settings.phone_privacy_reference == defaults["phone_privacy_reference"].default
    assert settings.phone_tts_provider == "kugelaudio"
    assert settings.phone_stt_language == "de-DE"
    assert settings.phone_transfer_number == ""


def test_a_transfer_needs_the_caller_id() -> None:
    complete = Settings(
        phone_transfer_number=" 49301234567 ",
        phone_caller_id_name="Hotline",
        phone_caller_id_number="49301234500",
    )
    assert complete.phone_transfer_number == "49301234567"
    with pytest.raises(ValidationError, match="PHONE_CALLER_ID_NAME"):
        Settings(phone_transfer_number="49301234567")
    with pytest.raises(ValidationError, match="PHONE_CALLER_ID_NAME"):
        Settings(phone_transfer_number="49301234567", phone_caller_id_number="49301234500")


# Fullwidth digits look like digits but are not ASCII.
FULLWIDTH = "".join(chr(0xFF10 + int(digit)) for digit in "49301234567")


@pytest.mark.parametrize(
    "number", ["+49301234567", "030 1234567", "12345", "4930123456789012", FULLWIDTH]
)
def test_phone_numbers_are_digits_only(number: str) -> None:
    with pytest.raises(ValidationError, match="6 to 15 digits"):
        Settings(
            phone_transfer_number=number,
            phone_caller_id_name="Hotline",
            phone_caller_id_number="49301234500",
        )
    with pytest.raises(ValidationError, match="6 to 15 digits"):
        Settings(phone_caller_id_number=number)


@pytest.mark.parametrize(
    "values",
    [
        {"phone_wait_seconds": 5},
        {"phone_wait_seconds": 0},
        {"phone_hold_lines_max": 0},
        {"phone_questions_max": 0},
        {"phone_tts_provider": "polly"},
        {"phone_stt_provider": "AZURE_VOICE_LIVE"},
    ],
    ids=str,
)
def test_values_out_of_range_are_refused(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_the_webhook_token_is_read_from_its_own_folder(tmp_path: Path) -> None:
    settings = Settings(phone_secrets_dir=tmp_path)
    with pytest.raises(SecretNotFoundError):
        settings.read_phone_secret("sipgate_webhook_token")
    (tmp_path / "sipgate_webhook_token").write_text("abc\n", encoding="utf-8")
    assert settings.read_phone_secret("sipgate_webhook_token").get_secret_value() == "abc"


# ----- sipgate-key and tailscale-key -------------------------------------------------------


def _load(folder: str, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"{name}_script", OPS / folder / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_the_webhook_token_is_new_each_time_and_only_for_the_api_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    module = _load("sipgate", "sipgate_key")
    target = tmp_path / "sipgate_webhook_token"
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    assert module.main(["set"], target) == 0
    first = target.read_text(encoding="utf-8").strip()
    output = capfd.readouterr().out
    # Shown exactly once, so it can be entered in sipgate Flow.
    assert output.count(first) == 1
    assert "no longer works" not in output
    assert len(first) >= 40
    info = target.stat()
    assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (10001, 10001, 0o400)
    assert module.main(["set"], target) == 0
    second = target.read_text(encoding="utf-8").strip()
    assert second != first
    assert "no longer works" in capfd.readouterr().out
    assert module.main(["delete"], target) == 0
    assert list(tmp_path.iterdir()) == []


def test_the_webhook_token_is_only_shown_in_a_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    assert _load("sipgate", "sipgate_key").main(["set"], tmp_path / "t") == 2
    assert list(tmp_path.iterdir()) == []
    assert "terminal" in capfd.readouterr().err


def _enter(monkeypatch: pytest.MonkeyPatch, value: str, terminal: bool = True) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: value)


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_the_auth_key_is_stored_for_root_only_and_never_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    module = _load("tailscale", "tailscale_key")
    target = tmp_path / "authkey"
    _enter(monkeypatch, f" {TS_KEY} ")
    assert module.main(["set"], target) == 0
    # containerboot reads TS_AUTHKEY=file:… as it is: no line break.
    assert target.read_text(encoding="utf-8") == TS_KEY
    info = target.stat()
    assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (0, 0, 0o400)
    output = capfd.readouterr()
    assert TS_KEY not in output.out + output.err
    assert module.main(["delete"], target) == 0
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "value",
    ["", "tskey-auth-", "tskey-client-abc", "tskey-auth-zwei worte", "tskey-auth-ü"],
    ids=str,
)
def test_invalid_auth_keys_store_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    _enter(monkeypatch, value)
    assert _load("tailscale", "tailscale_key").main(["set"], tmp_path / "authkey") == 2
    assert list(tmp_path.iterdir()) == []


def test_the_auth_key_needs_a_terminal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _enter(monkeypatch, TS_KEY, terminal=False)
    assert _load("tailscale", "tailscale_key").main(["set"], tmp_path / "authkey") == 2
    assert list(tmp_path.iterdir()) == []
