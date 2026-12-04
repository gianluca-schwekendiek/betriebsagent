"""Store or delete the Tailscale auth key of the phone tunnel (decision 0039).

The key is typed in without being shown and never printed. Runs as root in its own container
without network. Only phone-tunnel mounts the volume, read-only; tailscaled runs as root there.
The key is used once, at the tunnel's first login; afterwards the tunnel's state volume keeps the
login.
"""

import argparse
import getpass
import os
import sys
from collections.abc import Sequence
from pathlib import Path

TARGET = Path("/run/tailscale-secrets/authkey")
PREFIX = "tskey-auth-"
START = "docker compose --profile phone-tunnel up -d --force-recreate phone-tunnel"


def store(target: Path, value: str) -> None:
    """Replace the file in one step; only root can read it."""
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(value)
    os.chown(tmp, 0, 0)
    tmp.replace(target)


def _valid(value: str) -> bool:
    return (
        value.startswith(PREFIX)
        and len(value) > len(PREFIX)
        and value.isascii()
        and value.isprintable()
        and " " not in value
    )


def main(argv: Sequence[str] | None = None, target: Path = TARGET) -> int:
    parser = argparse.ArgumentParser(prog="tailscale-key")
    parser.add_argument("command", choices=["set", "delete"])
    if parser.parse_args(argv).command == "delete":
        target.unlink(missing_ok=True)
        sys.stdout.write("Tailscale auth key deleted\n")
        return 0
    if not sys.stdin.isatty():
        # Without a terminal, the input could be shown or recorded.
        sys.stderr.write("run this command in your own terminal window\n")
        return 2
    value = getpass.getpass(f"Tailscale auth key ({PREFIX}…) (input is hidden): ").strip()
    if not _valid(value):
        sys.stderr.write(f"nothing stored: the key must start with {PREFIX}\n")
        return 2
    store(target, value)
    sys.stdout.write(f"Tailscale auth key stored; to start the tunnel, run: {START}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
