"""The tools that enter the secrets of the prototype: ElevenLabs key and SIP account."""

import importlib.util
import os
import stat
import sys
from pathlib import Path
from types import ModuleType

import pytest

OPS = Path(__file__).resolve().parents[2] / "ops"


def _load(folder: str, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"{name}_script", OPS / folder / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def no_chown(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int, int]]:
    calls: list[tuple[str, int, int]] = []
    monkeypatch.setattr(os, "chown", lambda path, uid, gid: calls.append((str(path), uid, gid)))
    return calls


def test_the_elevenlabs_key_is_hidden_and_only_for_voicegw(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    no_chown: list[tuple[str, int, int]],
) -> None:
    module = _load("elevenlabs", "elevenlabs_key")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(module.getpass, "getpass", lambda _prompt: " sk_test_key \n")
    target = tmp_path / "elevenlabs_api_key"
    assert module.main(["set"], target) == 0
    assert target.read_text(encoding="utf-8") == "sk_test_key\n"
    assert stat.S_IMODE(target.stat().st_mode) & 0o077 == 0
    assert no_chown[0][1:] == (10001, 10001)
    assert "sk_test_key" not in capsys.readouterr().out
    assert module.main(["delete"], target) == 0
    assert not target.exists()


@pytest.mark.parametrize("key", ["", "with space", "ünïcode"])
def test_invalid_elevenlabs_keys_store_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    module = _load("elevenlabs", "elevenlabs_key")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(module.getpass, "getpass", lambda _prompt: key)
    assert module.main(["set"], tmp_path / "k") == 2
    assert not (tmp_path / "k").exists()


def test_the_elevenlabs_key_needs_a_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert _load("elevenlabs", "elevenlabs_key").main(["set"], tmp_path / "k") == 2


def test_the_sip_password_is_new_each_time_and_shown_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    no_chown: list[tuple[str, int, int]],
) -> None:
    module = _load("asterisk", "sip_account")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    target = tmp_path / "sip_password"
    assert module.main(["set"], target) == 0
    first = target.read_text(encoding="utf-8").strip()
    out = capsys.readouterr().out
    assert first in out
    assert "user name: 7001" in out
    assert len(first) >= 32
    assert stat.S_IMODE(target.stat().st_mode) & 0o077 == 0
    assert module.main(["set"], target) == 0
    assert target.read_text(encoding="utf-8").strip() != first
    assert "no longer works" in capsys.readouterr().out
    assert len(no_chown) == 2
    assert module.main(["delete"], target) == 0
    assert not target.exists()


def test_the_sip_password_is_only_shown_in_a_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    assert _load("asterisk", "sip_account").main(["set"], tmp_path / "p") == 2
    assert not (tmp_path / "p").exists()
