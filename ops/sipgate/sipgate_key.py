"""Create or delete the shared secret of the sipgate webhook (decision 0038).

`set` makes a new random token and shows it once, to be entered in sipgate Flow as the shared
secret (header X-API-TOKEN); a previous token stops working at once. `delete` turns the phone
endpoint off. Runs as root in its own container without network. Only the API mounts the volume,
read-only, and reads the file on every request.
"""

import argparse
import os
import secrets
import sys
from collections.abc import Sequence
from pathlib import Path

APP_UID = 10001  # user "app" in backend/Dockerfile
TARGET = Path("/run/sipgate-secrets/sipgate_webhook_token")


def store(target: Path, value: str) -> None:
    """Replace the file in one step; only the API user can read it."""
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(value + "\n")
    os.chown(tmp, APP_UID, APP_UID)
    tmp.replace(target)


def main(argv: Sequence[str] | None = None, target: Path = TARGET) -> int:
    parser = argparse.ArgumentParser(prog="sipgate-key")
    parser.add_argument("command", choices=["set", "delete"])
    if parser.parse_args(argv).command == "delete":
        target.unlink(missing_ok=True)
        sys.stdout.write("sipgate webhook token deleted; the phone endpoint is off\n")
        return 0
    if not sys.stdout.isatty():
        # The token is shown once; without a terminal, it could end up in a log.
        sys.stderr.write("run this command in your own terminal window\n")
        return 2
    replaced = target.exists()
    token = secrets.token_urlsafe(32)
    store(target, token)
    sys.stdout.write(
        "New sipgate webhook token. Enter it in sipgate Flow as the shared secret (X-API-TOKEN).\n"
        "It is shown only now:\n\n"
        f"{token}\n\n"
    )
    if replaced:
        sys.stdout.write("The previous token no longer works.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
