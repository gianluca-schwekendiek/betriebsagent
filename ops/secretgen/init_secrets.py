"""Create missing local secrets as files (once per volume). Prints names only, never values.

Each file is owned by the service user that needs it and has mode 0400; a secret shared by two
services is additionally group-readable (0440) for the second service's group:
postgres (uid 999) reads the superuser password, n8n (uid 1000) its database password and
encryption key, the app user (uid 10001) the rest.
Root-run tools (db-bootstrap, dev, e2e) can read all of them.

The password of the owner role app_owner goes to a second folder (milestone 9): only migrate,
migrate-workflows, db-bootstrap and dev mount it, never api, which runs as the same user.

A third folder holds copies of the two secrets of the mock systems for their own user (uid 10002),
the only ones that mocks and seed-mocks mount (decision 0007). The first folder stays the source:
every run brings the copies in line with it, also for an existing volume and after a restore.
"""

import base64
import os
import secrets
import sys
from collections.abc import Callable
from pathlib import Path

POSTGRES_UID = 999  # user "postgres" in the official postgres/pgvector images
APP_UID = 10001  # user "app" in backend/Dockerfile
N8N_UID = 1000  # user "node" in the n8nio/n8n image
MOCKS_UID = 10002  # user "mocks" in backend/Dockerfile


def _token() -> str:
    return secrets.token_urlsafe(32)


def _aes_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


def _password() -> str:
    return secrets.token_urlsafe(18)


# name -> (generator, owner uid, group gid)
SECRETS: dict[str, tuple[Callable[[], str], int, int]] = {
    "postgres_password": (_token, POSTGRES_UID, POSTGRES_UID),
    "app_db_password": (_token, APP_UID, APP_UID),
    "totp_encryption_key": (_aes_key, APP_UID, APP_UID),
    "seed_user_password": (_password, APP_UID, APP_UID),
    "n8n_db_password": (_token, N8N_UID, N8N_UID),
    "n8n_encryption_key": (_token, N8N_UID, N8N_UID),
    # The API sends it; n8n-import stores it as the credential of the webhook header auth.
    "n8n_webhook_token": (_token, APP_UID, N8N_UID),
    "mocks_db_password": (_token, APP_UID, APP_UID),
    # The mock service checks it (its copy); n8n-import stores it as a credential (step 3).
    "mocks_api_token": (_token, APP_UID, N8N_UID),
    # The API sends it to n8n-connect, which checks it (decision 0053).
    "n8n_connect_token": (_token, APP_UID, N8N_UID),
    # Key of the HMAC under which callers' numbers are stored (decision 0038); never the number.
    "phone_number_hmac_key": (_aes_key, APP_UID, APP_UID),
    # Read-only role for DBeaver on the server (decision 0066); only db-bootstrap and the person
    # who connects read it.
    "reader_db_password": (_token, APP_UID, APP_UID),
}

# Owner of the application's schemas; the migrations run as this role.
OWNER_SECRETS: dict[str, tuple[Callable[[], str], int, int]] = {
    "app_owner_db_password": (_token, APP_UID, APP_UID),
}

# Copied from the first folder for the mock systems.
MOCKS_SECRETS = ("mocks_db_password", "mocks_api_token")


def main(target: Path, owner_target: Path | None = None, mocks_target: Path | None = None) -> int:
    _create(target, SECRETS)
    if owner_target is not None:
        _create(owner_target, OWNER_SECRETS)
    if mocks_target is not None:
        _copy(target, mocks_target, MOCKS_SECRETS, MOCKS_UID)
    return 0


def _create(target: Path, wanted: dict[str, tuple[Callable[[], str], int, int]]) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name, (generate, owner, group) in wanted.items():
        path = target / name
        if not (path.exists() and path.read_text(encoding="utf-8").strip()):
            tmp = path.with_name(f".{name}.tmp")
            tmp.write_text(generate() + "\n", encoding="utf-8")
            tmp.replace(path)
            sys.stdout.write(f"created secret: {name}\n")
        # Enforce owner and mode on every run (idempotent).
        os.chown(path, owner, group)
        path.chmod(0o400 if owner == group else 0o440)


def _copy(source: Path, target: Path, names: tuple[str, ...], owner: int) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        value = (source / name).read_bytes()
        path = target / name
        if not path.exists() or path.read_bytes() != value:
            tmp = path.with_name(f".{name}.tmp")
            tmp.write_bytes(value)
            tmp.replace(path)
            sys.stdout.write(f"copied secret: {name}\n")
        # Enforce owner and mode on every run (idempotent).
        os.chown(path, owner, owner)
        path.chmod(0o400)


if __name__ == "__main__":
    targets = [Path(arg) for arg in sys.argv[1:4]]
    sys.exit(main(*targets) if targets else main(Path("/run/secrets")))
