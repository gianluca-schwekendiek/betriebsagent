"""Store or delete the ElevenLabs API key of voicegw (decision 0065). It is typed in without being
shown and never printed.

Runs as root in its own container without network. Only voicegw mounts the volume, read-only.
"""

import argparse
import getpass
import os
import sys
from collections.abc import Sequence
from pathlib import Path

APP_UID = 10001  # the user of voicegw
TARGET = Path("/run/voice-secrets/elevenlabs_api_key")


def store(target: Path, key: str) -> None:
    """Replace the file in one step; only voicegw's user can read it."""
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(key + "\n")
    os.chown(tmp, APP_UID, APP_UID)
    tmp.replace(target)


def main(argv: Sequence[str] | None = None, target: Path = TARGET) -> int:
    parser = argparse.ArgumentParser(prog="elevenlabs-key")
    parser.add_argument("command", choices=["set", "delete"])
    if parser.parse_args(argv).command == "delete":
        target.unlink(missing_ok=True)
        sys.stdout.write("ElevenLabs API key deleted\n")
        return 0
    if not sys.stdin.isatty():
        # Without a terminal, the input could be shown or recorded.
        sys.stderr.write("run this command in your own terminal window\n")
        return 2
    key = getpass.getpass("ElevenLabs API key (input is hidden): ").strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        sys.stderr.write("nothing stored: the key is empty or contains invalid characters\n")
        return 2
    store(target, key)
    sys.stdout.write("ElevenLabs API key stored\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
