"""Store or delete the key of the Google service account for Vertex AI (decision 0062).

The key is a JSON file. It comes in through a redirect and is never printed, in PowerShell:
`Get-Content <file> -Raw | docker compose run --rm -T vertex-key`. Runs as root in its own
container without network. Only the API mounts the volume, read-only.
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

APP_UID = 10001  # user "app" in backend/Dockerfile
# The same file as vertex-login writes; the API takes whichever was stored last.
TARGET = Path("/run/vertex-secrets/credentials.json")
# A key of a service account has a few kilobytes.
MAX_CHARS = 20_000
_FIELDS = ("project_id", "private_key", "client_email", "token_uri")


def store(target: Path, text: str) -> None:
    """Replace the file in one step; only the API user can read it."""
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
    os.chown(tmp, APP_UID, APP_UID)
    tmp.replace(target)


def _checked(text: str) -> dict[str, object] | None:
    """The key, if it is the JSON key of a service account; else None. Says nothing about why, so
    no part of the input appears in an error."""
    if not text.strip() or len(text) > MAX_CHARS:
        return None
    try:
        key = json.loads(text)
    except ValueError:
        return None
    if not isinstance(key, dict) or key.get("type") != "service_account":
        return None
    if not all(isinstance(key.get(field), str) and key[field] for field in _FIELDS):
        return None
    return key


def main(
    argv: Sequence[str] | None = None, target: Path = TARGET, source: TextIO | None = None
) -> int:
    parser = argparse.ArgumentParser(prog="vertex-key")
    parser.add_argument("command", choices=["set", "delete"], nargs="?", default="set")
    if parser.parse_args(argv).command == "delete":
        target.unlink(missing_ok=True)
        sys.stdout.write("Vertex key deleted\n")
        return 0
    source = source or sys.stdin
    if source.isatty():
        # Typed in, the key would be shown on the screen.
        sys.stderr.write(
            "pass the key file through a redirect, see docs/VERTEX.md; nothing stored\n"
        )
        return 2
    text = source.read(MAX_CHARS + 1)
    key = _checked(text)
    if key is None:
        sys.stderr.write("nothing stored: this is not the JSON key of a service account\n")
        return 2
    store(target, json.dumps(key))
    sys.stdout.write(f"Vertex key stored (project {key['project_id']})\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
