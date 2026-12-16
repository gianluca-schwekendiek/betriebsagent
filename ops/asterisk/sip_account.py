"""Create or delete the SIP account of the test phone (decision 0065, prototype).

`set` makes a new random password and shows it once, with the user name, to be entered in the SIP
app on the phone; a previous password stops working when Asterisk reloads. `delete` removes it, and
nobody can register any more. Runs as root in its own container without network. Only the
telephone system (pbx) mounts the volume, read-only.
"""

import argparse
import os
import secrets
import sys
from collections.abc import Sequence
from pathlib import Path

APP_UID = 10001  # the user of pbx and voicegw
TARGET = Path("/run/voice-secrets/sip_password")
# The test phone's extension: digits only, so that api can keep its number as an HMAC and the
# privacy tools find its calls (`export-person --phone 7001`).
USER = "7001"


def store(target: Path, value: str) -> None:
    """Replace the file in one step; only the user of pbx can read it."""
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.unlink(missing_ok=True)
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(value + "\n")
    os.chown(tmp, APP_UID, APP_UID)
    tmp.replace(target)


def main(argv: Sequence[str] | None = None, target: Path = TARGET) -> int:
    parser = argparse.ArgumentParser(prog="sip-account")
    parser.add_argument("command", choices=["set", "delete"])
    if parser.parse_args(argv).command == "delete":
        target.unlink(missing_ok=True)
        sys.stdout.write("SIP account deleted; reload pbx so that nobody can register\n")
        return 0
    if not sys.stdout.isatty():
        # The password is shown once; without a terminal, it could end up in a log.
        sys.stderr.write("run this command in your own terminal window\n")
        return 2
    replaced = target.exists()
    password = secrets.token_urlsafe(24)
    store(target, password)
    sys.stdout.write(
        "New SIP account of the test phone. Enter it in the SIP app. It is shown only now:\n\n"
        f"user name: {USER}\npassword:  {password}\n\n"
    )
    if replaced:
        sys.stdout.write("The previous password no longer works once pbx has reloaded.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
