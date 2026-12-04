"""Build step for aws_signing_helper: only the known architectures, only with the right checksum."""

import hashlib
import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "aws" / "fetch_signing_helper.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fetch_signing_helper", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["fetch_signing_helper"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fetch(monkeypatch: pytest.MonkeyPatch) -> tuple[ModuleType, list[str]]:
    """The script with a fake download that records the URL and returns b"binary"."""
    module = _load()
    urls: list[str] = []

    def urlopen(url: str, timeout: float) -> Any:
        assert timeout > 0
        urls.append(url)
        return io.BytesIO(b"binary")

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    return module, urls


def test_a_matching_checksum_writes_an_executable(
    fetch: tuple[ModuleType, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, urls = fetch
    monkeypatch.setitem(
        module.RELEASES, "arm64", ("Aarch64", hashlib.sha256(b"binary").hexdigest())
    )
    target = tmp_path / "aws_signing_helper"

    assert module.main(["fetch", "arm64", str(target)]) == 0

    assert target.read_bytes() == b"binary"
    assert target.stat().st_mode & 0o111
    assert urls == [
        "https://rolesanywhere.amazonaws.com/releases/1.8.6/Aarch64/Linux/Amzn2023/aws_signing_helper"
    ]


def test_a_wrong_checksum_writes_nothing(
    fetch: tuple[ModuleType, list[str]], tmp_path: Path
) -> None:
    module, _ = fetch
    target = tmp_path / "aws_signing_helper"
    assert module.main(["fetch", "amd64", str(target)]) == 1
    assert not target.exists()


@pytest.mark.parametrize("arguments", [["fetch"], ["fetch", "386", "x"], ["fetch", "arm64"]])
def test_unknown_architectures_are_refused(
    fetch: tuple[ModuleType, list[str]], arguments: list[str]
) -> None:
    module, urls = fetch
    assert module.main(arguments) == 2
    assert urls == []


def test_the_pinned_checksums_are_sha256() -> None:
    for arch, checksum in _load().RELEASES.values():
        assert arch in {"X86_64", "Aarch64"}
        assert len(checksum) == 64
        int(checksum, 16)
