"""Create missing local secrets as files (once per volume). Prints names only, never values.

Each file is owned by the only service user that needs it and has mode 0400:
postgres (uid 999) reads the superuser password, the app user (uid 10001) the rest.
Root-run tools (db-bootstrap, dev, e2e) can read all of them.
"""

import base64
import os
import secrets
import sys
from collections.abc import Callable
from pathlib import Path

POSTGRES_UID = 999  # user "postgres" in the official postgres/pgvector images
APP_UID = 10001  # user "app" in backend/Dockerfile


def _token() -> str:
    return secrets.token_urlsafe(32)


def _aes_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


def _password() -> str:
    return secrets.token_urlsafe(18)


SECRETS: dict[str, tuple[Callable[[], str], int]] = {
    "postgres_password": (_token, POSTGRES_UID),
    "app_db_password": (_token, APP_UID),
    "totp_encryption_key": (_aes_key, APP_UID),
    "seed_user_password": (_password, APP_UID),
}


def main(target: Path) -> int:
    target.mkdir(parents=True, exist_ok=True)
    for name, (generate, owner) in SECRETS.items():
        path = target / name
        if not (path.exists() and path.read_text(encoding="utf-8").strip()):
            tmp = path.with_name(f".{name}.tmp")
            tmp.write_text(generate() + "\n", encoding="utf-8")
            tmp.replace(path)
            sys.stdout.write(f"created secret: {name}\n")
        # Enforce owner and mode on every run (idempotent).
        os.chown(path, owner, owner)
        path.chmod(0o400)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else "/run/secrets")))
