"""Store or delete the OAuth client of Google Workspace (decision 0060). Client ID and client
secret are typed in without being shown and never printed.

Runs as root in its own container without network. Only n8n-connect mounts the volume,
read-only: it builds the sign-in link, exchanges the code and creates the credential in n8n, so
the app never sees the secret or a token.
"""

import argparse
import getpass
import os
import sys
from collections.abc import Sequence
from pathlib import Path

NODE_UID = 1000  # user "node" in the n8n image, which runs n8n-connect
TARGET = Path("/run/google-secrets")
# n8n-connect reads the files for every sign-in; nothing has to be restarted.
CLIENT_ID_FILE = "google_client_id"
CLIENT_SECRET_FILE = "google_client_secret"  # noqa: S105 - the name of a file, not a secret
_ID_SUFFIX = ".apps.googleusercontent.com"
_MIN_LENGTH = 10
_MAX_LENGTH = 300


def store(target: Path, value: str) -> None:
    """Replace the file in one step; only n8n-connect's user can read it."""
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(value + "\n")
    os.chown(tmp, NODE_UID, NODE_UID)
    tmp.replace(target)


def _plain(value: str) -> bool:
    return (
        _MIN_LENGTH <= len(value) <= _MAX_LENGTH
        and value.isascii()
        and value.isprintable()
        and " " not in value
    )


def valid_client_id(value: str) -> bool:
    return _plain(value) and value.endswith(_ID_SUFFIX) and len(value) > len(_ID_SUFFIX)


def main(argv: Sequence[str] | None = None, target: Path = TARGET) -> int:
    parser = argparse.ArgumentParser(prog="google-key")
    parser.add_argument("command", choices=["set", "delete"])
    if parser.parse_args(argv).command == "delete":
        for name in (CLIENT_ID_FILE, CLIENT_SECRET_FILE):
            (target / name).unlink(missing_ok=True)
        sys.stdout.write("Google OAuth client deleted; Gmail can no longer be connected\n")
        return 0
    if not sys.stdin.isatty():
        # Without a terminal, the input could be shown or recorded.
        sys.stderr.write("run this command in your own terminal window\n")
        return 2
    client_id = getpass.getpass(f"Client ID (…{_ID_SUFFIX}, input is hidden): ").strip()
    if not valid_client_id(client_id):
        sys.stderr.write(f"nothing stored: the client ID must end with {_ID_SUFFIX}\n")
        return 2
    secret = getpass.getpass("Client secret (input is hidden): ").strip()
    if not _plain(secret):
        sys.stderr.write("nothing stored: the client secret looks incomplete\n")
        return 2
    store(target / CLIENT_ID_FILE, client_id)
    store(target / CLIENT_SECRET_FILE, secret)
    sys.stdout.write("Google OAuth client stored; connect Gmail on the page Pipelines\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
