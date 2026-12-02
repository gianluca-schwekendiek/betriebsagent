"""Store or delete the Slack tokens. They are typed in without being shown and never printed.

Runs as root in its own container without network. Only the API mounts the volume, read-only.
"""

import argparse
import getpass
import os
import sys
from collections.abc import Sequence
from pathlib import Path

APP_UID = 10001  # user "app" in backend/Dockerfile
TARGET = Path("/run/slack-secrets")
# api reads the tokens only at start; plain "up -d" leaves a running container as it is.
RESTART = "docker compose up -d --wait --no-deps --force-recreate api"
# File name, prompt and prefix of each token (docs/SLACK.md).
TOKENS = (
    ("slack_bot_token", "Bot User OAuth Token (xoxb-…)", "xoxb-"),
    ("slack_app_token", "App-Level Token (xapp-…)", "xapp-"),
)


def store(target: Path, value: str) -> None:
    """Replace the file in one step; only the API user can read it."""
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(value + "\n")
    os.chown(tmp, APP_UID, APP_UID)
    tmp.replace(target)


def _valid(value: str, prefix: str) -> bool:
    return (
        value.startswith(prefix)
        and len(value) > len(prefix)
        and value.isascii()
        and value.isprintable()
        and " " not in value
    )


def main(argv: Sequence[str] | None = None, target: Path = TARGET) -> int:
    parser = argparse.ArgumentParser(prog="slack-key")
    parser.add_argument("command", choices=["set", "delete"])
    if parser.parse_args(argv).command == "delete":
        for name, _, _ in TOKENS:
            (target / name).unlink(missing_ok=True)
        sys.stdout.write(f"Slack tokens deleted; to turn Slack off, run: {RESTART}\n")
        return 0
    if not sys.stdin.isatty():
        # Without a terminal, the input could be shown or recorded.
        sys.stderr.write("run this command in your own terminal window\n")
        return 2
    values: list[tuple[str, str]] = []
    for name, prompt, prefix in TOKENS:
        value = getpass.getpass(f"{prompt} (input is hidden): ").strip()
        if not _valid(value, prefix):
            sys.stderr.write(f"nothing stored: the token must start with {prefix}\n")
            return 2
        values.append((name, value))
    for name, value in values:
        store(target / name, value)
    sys.stdout.write(f"Slack tokens stored; to use them, run: {RESTART}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
