"""Bedrock API key and access check: the key is never shown, and nothing leaves the EU unnoticed."""

import importlib.util
import os
import stat
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.agent import cli
from app.core.settings import Settings

SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "bedrock" / "api_key.py"
KEY = "bedrock-api-key-test-value"
ACCOUNT_ID = "123456789012"
EU = ["eu-central-1", "eu-north-1", "eu-south-1", "eu-south-2", "eu-west-1", "eu-west-3"]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bedrock_api_key_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _enter(monkeypatch: pytest.MonkeyPatch, value: str, *, terminal: bool = True) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: value)


# ----- key ----------------------------------------------------------------------------


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_key_is_stored_for_the_api_user_only_and_never_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    module, target = _load(), tmp_path / "bedrock_api_key"
    for value in ("old-key", f"  {KEY}\n"):
        _enter(monkeypatch, value)
        assert module.main(["set"], target) == 0
    assert target.read_text(encoding="utf-8") == KEY + "\n"
    info = target.stat()
    assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (10001, 10001, 0o400)
    assert list(tmp_path.iterdir()) == [target]
    output = capfd.readouterr()
    assert KEY not in output.out + output.err

    assert module.main(["delete"], target) == 0
    assert module.main(["delete"], target) == 0
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("value", ["", "   ", "two words", "line\nbreak", "schlüssel", "nul\x00"])
def test_invalid_keys_are_not_stored(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    value: str,
) -> None:
    _enter(monkeypatch, value)
    assert _load().main(["set"], tmp_path / "key") == 2
    assert list(tmp_path.iterdir()) == []
    assert "nothing stored" in capfd.readouterr().err


def test_key_needs_a_terminal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _enter(monkeypatch, KEY, terminal=False)
    assert _load().main(["set"], tmp_path / "key") == 2
    assert list(tmp_path.iterdir()) == []


# ----- access check -------------------------------------------------------------------


def _denied(operation: str) -> ClientError:
    message = f"User arn:aws:iam::{ACCOUNT_ID}:user/somebody is not authorized"
    return ClientError({"Error": {"Code": "AccessDeniedException", "Message": message}}, operation)


class FakeBedrock:
    """Only has the three read operations: any other call would fail."""

    def __init__(
        self, regions: list[str], *, profile_denied: bool = False, retention_denied: bool = False
    ) -> None:
        self.regions = regions
        self.profile_denied = profile_denied
        self.retention_denied = retention_denied

    def get_inference_profile(self, **arguments: str) -> dict[str, Any]:
        assert arguments == {"inferenceProfileIdentifier": "eu.anthropic.claude-haiku-5-5"}
        if self.profile_denied:
            raise _denied("GetInferenceProfile")
        arn = "arn:aws:bedrock:{}::foundation-model/anthropic.claude-haiku-5-5"
        models = [{"modelArn": arn.format(region)} for region in self.regions]
        return {"status": "ACTIVE", "models": models}

    def get_foundation_model_availability(self, **arguments: str) -> dict[str, Any]:
        assert arguments == {"modelId": "anthropic.claude-haiku-5-5"}
        return {"agreementAvailability": {"status": "AVAILABLE"}}

    def get_account_data_retention(self) -> dict[str, str]:
        if self.retention_denied:
            raise _denied("GetAccountDataRetention")
        return {"mode": "inherit"}


@pytest.mark.parametrize(
    ("client", "code", "expected"),
    [
        (FakeBedrock(EU), 0, "result: all destinations are in the EU"),
        (FakeBedrock(EU), 0, "region: inherit"),
        (FakeBedrock(EU, retention_denied=True), 0, "not readable (AccessDeniedException)"),
        (FakeBedrock([*EU, "eu-west-2"]), 1, "STOP"),
        (FakeBedrock([*EU, "eu-central-2"]), 1, "STOP"),
        (FakeBedrock([""]), 1, "STOP"),
        (FakeBedrock([]), 1, "STOP"),
        (FakeBedrock(EU, profile_denied=True), 1, "not readable (AccessDeniedException)"),
    ],
)
def test_check_stops_unless_all_destinations_are_in_the_eu(
    client: FakeBedrock, code: int, expected: str
) -> None:
    output: list[str] = []
    assert cli.check(Settings(), client, output.append) == code
    text = "".join(output)
    assert expected in text
    assert ACCOUNT_ID not in text


def _use(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    monkeypatch.setattr(cli, "get_settings", lambda: settings)


def test_check_uses_the_stored_key_without_printing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "bedrock_api_key").write_text(KEY, encoding="utf-8")
    _use(monkeypatch, Settings(bedrock_secrets_dir=tmp_path))
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "from-environment")
    created: list[tuple[str, str]] = []

    def client(service: str, *, region_name: str, config: object) -> FakeBedrock:
        assert config is not None
        assert os.environ["AWS_BEARER_TOKEN_BEDROCK"] == KEY
        created.append((service, region_name))
        return FakeBedrock(EU)

    monkeypatch.setattr("boto3.client", client)
    assert cli.main(["bedrock-check"]) == 0
    # The control plane only: there is no way to call a model.
    assert created == [("bedrock", "eu-central-1")]
    output = capsys.readouterr()
    assert KEY not in output.out + output.err


def test_check_needs_a_key_and_allowed_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_client(*_args: object, **_options: object) -> None:
        pytest.fail("AWS must not be called")

    monkeypatch.setattr("boto3.client", no_client)
    _use(monkeypatch, Settings(bedrock_secrets_dir=tmp_path))
    assert cli.main(["bedrock-check"]) == 2
    assert "no API key" in capsys.readouterr().err
    _use(monkeypatch, Settings(bedrock_secrets_dir=tmp_path, bedrock_region="us-east-1"))
    assert cli.main(["bedrock-check"]) == 2
    assert "bedrock_region" in capsys.readouterr().err
