"""Start Asterisk for the prototype of the own telephony (decision 0065).

Runs as root only to prepare: it writes the configuration from the templates into the tmpfs
/etc/asterisk, fills in the settings and secrets, copies the TLS certificate where only Asterisk's
user can read it, and creates the ARI password once. Then Asterisk runs in the foreground and
drops to the user pbx (`-U pbx -G pbx`).

Settings (environment):
- PBX_PUBLIC_ADDRESS: the server's public IP, for SIP and RTP behind Docker's NAT; only in the
  server's .env, never in the repository. Empty locally.
- PBX_LOCAL_NET: networks that are not behind the NAT (default: Docker's 172.16.0.0/12).
- PBX_AGENT_EXTENSION (100), VOICEGW_HANDOVER_EXTENSION, PBX_RTP_START, PBX_RTP_END.
- PBX_TLS_CERT, PBX_TLS_KEY: certificate and key; without them a self-signed pair is made, which
  serves only for local tests.
"""

import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Final

TEMPLATES: Final = Path("/etc/asterisk-templates")
CONF: Final = Path("/etc/asterisk")
SECRETS: Final = Path("/run/voice-secrets")
TLS: Final = Path("/run/pbx-tls")
STATE_DIRS: Final = (
    "/var/lib/asterisk-db",
    "/var/spool/asterisk",
    "/var/run/asterisk",
    "/var/log/asterisk",
)
PBX_UID: Final = 10001
SIP_USER: Final = "7001"
_SAFE: Final = re.compile(r"[A-Za-z0-9._:/-]*")
_PLACEHOLDER: Final = re.compile(r"@@([A-Z_]+)@@")


class StartError(Exception):
    pass


def setting(name: str, default: str | None = None, *, pattern: re.Pattern[str] = _SAFE) -> str:
    value = os.environ.get(name, default or "").strip()
    if not pattern.fullmatch(value):
        msg = f"{name} contains characters that are not allowed"
        raise StartError(msg)
    return value


def secret(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        msg = f"{path.name} is missing; create it first (see voicegw/README.md)"
        raise StartError(msg) from exc
    if not value or not _SAFE.fullmatch(value):
        msg = f"{path.name} is empty or invalid"
        raise StartError(msg)
    return value


def ari_password(path: Path) -> str:
    """Created once; voicegw reads the same file."""
    if not path.exists():
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(secrets.token_urlsafe(32) + "\n")
        os.chown(path, PBX_UID, PBX_UID)
    return secret(path)


def private_copy(source: Path, target: Path) -> None:
    shutil.copyfile(source, target)
    target.chmod(0o400)
    os.chown(target, PBX_UID, PBX_UID)


def tls_files(cert: str, key: str) -> None:
    TLS.mkdir(mode=0o700, exist_ok=True)
    os.chown(TLS, PBX_UID, PBX_UID)
    if cert and key:
        private_copy(Path(cert), TLS / "cert.pem")
        private_copy(Path(key), TLS / "key.pem")
        return
    subprocess.run(  # noqa: S603
        [  # noqa: S607
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30",
            "-subj", "/CN=pbx.localhost",
            "-keyout", str(TLS / "key.pem"), "-out", str(TLS / "cert.pem"),
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    for name in ("cert.pem", "key.pem"):
        (TLS / name).chmod(0o400)
        os.chown(TLS / name, PBX_UID, PBX_UID)


def render(values: dict[str, str]) -> None:
    for template in sorted(TEMPLATES.glob("*.conf")):
        text = template.read_text(encoding="utf-8")
        missing = set(_PLACEHOLDER.findall(text)) - values.keys()
        if missing:
            msg = f"{template.name}: no value for {sorted(missing)}"
            raise StartError(msg)
        target = CONF / template.name
        target.write_text(_PLACEHOLDER.sub(lambda m: values[m.group(1)], text), encoding="utf-8")
        target.chmod(0o440)
        os.chown(target, 0, PBX_UID)


def prepare() -> int:
    """0 when Asterisk can start, 2 otherwise."""
    try:
        handover = setting("VOICEGW_HANDOVER_EXTENSION", pattern=re.compile(r"\d{2,6}"))
        agent = setting("PBX_AGENT_EXTENSION", "100", pattern=re.compile(r"\d{2,6}"))
        public = setting("PBX_PUBLIC_ADDRESS")
        values = {
            "AGENT_EXTENSION": agent,
            "HANDOVER_EXTENSION": handover,
            "SIP_USER": SIP_USER,
            "SIP_PASSWORD": secret(SECRETS / "sip_password"),
            "ARI_PASSWORD": ari_password(SECRETS / "ari_password"),
            "LOCAL_NET": setting("PBX_LOCAL_NET", "172.16.0.0/12"),
            # Without a public address (locally) the NAT lines stay comments.
            "NAT": "" if public else ";",
            "PUBLIC_ADDRESS": public or "127.0.0.1",
            "RTP_START": setting("PBX_RTP_START", "10000", pattern=re.compile(r"\d{4,5}")),
            "RTP_END": setting("PBX_RTP_END", "10019", pattern=re.compile(r"\d{4,5}")),
        }
        tls_files(setting("PBX_TLS_CERT"), setting("PBX_TLS_KEY"))
        for directory in STATE_DIRS:
            Path(directory).mkdir(parents=True, exist_ok=True)
            os.chown(directory, PBX_UID, PBX_UID)
        render(values)
    except (StartError, OSError, subprocess.CalledProcessError) as exc:
        sys.stderr.write(f"pbx does not start: {exc}\n")
        return 2
    return 0


if __name__ == "__main__":
    if prepare() != 0:
        sys.exit(2)
    os.execv("/usr/sbin/asterisk", ["asterisk", "-f", "-U", "pbx", "-G", "pbx"])  # noqa: S606
