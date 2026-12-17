"""The entrypoint of the pbx image: settings, secrets and the rendered configuration."""

import importlib.util
import os
import re
import stat
from pathlib import Path
from types import ModuleType

import pytest

ASTERISK = Path(__file__).resolve().parents[2] / "ops" / "asterisk"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pbx_entrypoint", ASTERISK / "entrypoint.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def entry(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = _load()
    monkeypatch.setattr(os, "chown", lambda *_args: None)
    return module


def test_settings_refuse_characters_that_could_change_the_configuration(
    entry: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PBX_PUBLIC_ADDRESS", "203.0.113.7")
    assert entry.setting("PBX_PUBLIC_ADDRESS") == "203.0.113.7"
    for bad in ("1.2.3.4\nallow=all", "a;b", "x y"):
        monkeypatch.setenv("PBX_PUBLIC_ADDRESS", bad)
        with pytest.raises(entry.StartError):
            entry.setting("PBX_PUBLIC_ADDRESS")
    monkeypatch.setenv("VOICEGW_HANDOVER_EXTENSION", "0151123")
    with pytest.raises(entry.StartError):
        entry.setting("VOICEGW_HANDOVER_EXTENSION", pattern=re.compile(r"\d{2,6}"))


def test_the_ari_password_is_made_once(entry: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "ari_password"
    first = entry.ari_password(path)
    assert len(first) >= 32
    assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    assert entry.ari_password(path) == first


def test_missing_secrets_stop_the_start(entry: ModuleType, tmp_path: Path) -> None:
    with pytest.raises(entry.StartError, match="sip_password"):
        entry.secret(tmp_path / "sip_password")


def test_the_real_templates_render_completely(
    entry: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(entry, "TEMPLATES", ASTERISK / "conf")
    monkeypatch.setattr(entry, "CONF", tmp_path)
    values = {
        "AGENT_EXTENSION": "100",
        "HANDOVER_EXTENSION": "700200",
        "SIP_USER": "7001",
        "SIP_PASSWORD": "pw-sip",
        "ARI_PASSWORD": "pw-ari",
        "LOCAL_NET": "172.16.0.0/12",
        "NAT": ";",
        "PUBLIC_ADDRESS": "127.0.0.1",
        "RTP_START": "10000",
        "RTP_END": "10019",
    }
    entry.render(values)
    pjsip = (tmp_path / "pjsip.conf").read_text(encoding="utf-8")
    assert "password = pw-sip" in pjsip
    assert ";external_media_address = 127.0.0.1" in pjsip
    assert "@@" not in "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.conf"))
    dialplan = (tmp_path / "extensions.conf").read_text(encoding="utf-8")
    assert "exten => 100,1,Stasis(voicegw,incoming)" in dialplan
    assert "exten => 700200,1,Answer()" in dialplan
    with pytest.raises(entry.StartError, match="no value"):
        entry.render({k: v for k, v in values.items() if k != "SIP_PASSWORD"})
