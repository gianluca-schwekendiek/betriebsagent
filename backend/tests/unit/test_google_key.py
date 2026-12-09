"""The input tool `google-key` (decision 0060): hidden input, files only for n8n-connect."""

import importlib.util
import os
import stat
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "google" / "google_key.py"
# Made-up values in the format of Google's console.
CLIENT_ID = "123456789012-abcdefghijklmnop.apps.googleusercontent.com"
SECRET = "GOCSPX-test-secret-0123456789"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("google_key_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _enter(monkeypatch: pytest.MonkeyPatch, *values: str, terminal: bool = True) -> None:
    answers = iter(values)
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(answers))


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_the_client_is_stored_for_n8n_connect_only_and_never_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    module = _load()
    _enter(monkeypatch, f" {CLIENT_ID} ", SECRET)
    assert module.main(["set"], tmp_path) == 0
    for name, value in (("google_client_id", CLIENT_ID), ("google_client_secret", SECRET)):
        target = tmp_path / name
        assert target.read_text(encoding="utf-8") == value + "\n"
        info = target.stat()
        assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (1000, 1000, 0o400)
    output = capfd.readouterr()
    assert CLIENT_ID not in output.out + output.err
    assert SECRET not in output.out + output.err
    assert module.main(["delete"], tmp_path) == 0
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "values",
    [
        ("", SECRET),
        ("123-abc.example.com", SECRET),
        (".apps.googleusercontent.com", SECRET),
        (CLIENT_ID, ""),
        (CLIENT_ID, "zwei worte geheim"),
        (CLIENT_ID, "kurz"),
        (CLIENT_ID, "GOCSPX-ä-umlaut-0123"),
    ],
    ids=str,
)
def test_invalid_input_stores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, values: tuple[str, str]
) -> None:
    _enter(monkeypatch, *values)
    assert _load().main(["set"], tmp_path) == 2
    assert list(tmp_path.iterdir()) == []


def test_the_client_needs_a_terminal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _enter(monkeypatch, CLIENT_ID, SECRET, terminal=False)
    assert _load().main(["set"], tmp_path) == 2
    assert list(tmp_path.iterdir()) == []
