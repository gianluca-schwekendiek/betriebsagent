"""User administration from the command line: `python -m app.auth.cli <command>`.

Export and deletion per person cover all modules: `python -m app.privacy.cli`.
"""

import argparse
import asyncio
import getpass
import sys
from collections.abc import Awaitable, Callable

from app.auth.service import TEST_USERS, AuthService
from app.auth.types import AuthError, SetupCode
from app.core.db import Database, database_url
from app.core.settings import Settings, get_settings

Handler = Callable[[AuthService, Settings, argparse.Namespace], Awaitable[int]]


def _read_password(*, from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    return getpass.getpass("Passwort: ")


def _write(text: str) -> None:
    sys.stdout.write(text + "\n")


def _report(*, ok: bool, message: str) -> int:
    _write(message if ok else "unknown user")
    return 0 if ok else 1


def _show_setup_code(issued: SetupCode | None) -> int:
    """Shown once: only its hash is stored. Hand it to the person on another way than the
    password (milestone 9)."""
    if issued is None:
        _write("no setup code: unknown user, or the second factor is set up already")
        return 1
    expires = issued.expires_at.isoformat(timespec="minutes")
    _write(f"setup code for the second factor (valid until {expires}): {issued.code}")
    return 0


async def _create_user(service: AuthService, _settings: Settings, args: argparse.Namespace) -> int:
    password = _read_password(from_stdin=args.password_stdin)
    user_id = await service.create_user(
        args.email, args.name, password, tuple(args.role), tuple(args.area)
    )
    _write(f"created user {user_id}")
    return _show_setup_code(await service.issue_setup_code(args.email))


async def _set_password(service: AuthService, _settings: Settings, args: argparse.Namespace) -> int:
    ok = await service.set_password(args.email, _read_password(from_stdin=args.password_stdin))
    return _report(ok=ok, message="password set")


async def _reset_second_factor(
    service: AuthService, _settings: Settings, args: argparse.Namespace
) -> int:
    if not await service.reset_second_factor(args.email):
        return _report(ok=False, message="")
    _write("second factor reset")
    return _show_setup_code(await service.issue_setup_code(args.email))


async def _setup_code(service: AuthService, _settings: Settings, args: argparse.Namespace) -> int:
    """A new code, for example after the old one expired; the old one stops working."""
    return _show_setup_code(await service.issue_setup_code(args.email))


async def _grant_role(service: AuthService, _settings: Settings, args: argparse.Namespace) -> int:
    """For example `admin`, which only the command line gives (decision 0046)."""
    ok = await service.grant_role(args.email, args.role)
    return _report(ok=ok, message=f"role {args.role} granted")


async def _revoke_role(service: AuthService, _settings: Settings, args: argparse.Namespace) -> int:
    ok = await service.revoke_role(args.email, args.role)
    return _report(ok=ok, message=f"role {args.role} revoked")


async def _purge_sessions(
    service: AuthService, _settings: Settings, _args: argparse.Namespace
) -> int:
    _write(f"deleted {await service.purge_expired_sessions()} expired sessions")
    return 0


async def _seed_test_users(
    service: AuthService, settings: Settings, _args: argparse.Namespace
) -> int:
    password = settings.read_secret("seed_user_password").get_secret_value()
    created = await service.seed_test_users(password)
    _write(f"created {len(created)} test users")
    return 0


async def _test_logins(_service: AuthService, settings: Settings, _args: argparse.Namespace) -> int:
    if settings.app_env == "production":
        _write("not available in production")
        return 2
    for email, name, _, _ in TEST_USERS:
        _write(f"{email}  ({name})")
    password = settings.read_secret("seed_user_password").get_secret_value()
    _write(f"password for all test users: {password}")
    _write("setup code of the second factor, for test users without one: the same")
    return 0


HANDLERS: dict[str, Handler] = {
    "create-user": _create_user,
    "set-password": _set_password,
    "reset-second-factor": _reset_second_factor,
    "setup-code": _setup_code,
    "grant-role": _grant_role,
    "revoke-role": _revoke_role,
    "purge-sessions": _purge_sessions,
    "seed-test-users": _seed_test_users,
    "test-logins": _test_logins,
}


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    db = Database(database_url(settings))
    try:
        return await HANDLERS[args.command](AuthService(db, settings), settings, args)
    except AuthError as exc:
        _write(f"error: {type(exc).__name__}: {exc}")
        return 1
    finally:
        await db.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.auth.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", action="append", default=[])
    create.add_argument("--area", action="append", default=[])
    create.add_argument("--password-stdin", action="store_true")

    set_pw = sub.add_parser("set-password")
    set_pw.add_argument("--email", required=True)
    set_pw.add_argument("--password-stdin", action="store_true")

    reset = sub.add_parser("reset-second-factor")
    reset.add_argument("--email", required=True)

    setup_code = sub.add_parser("setup-code")
    setup_code.add_argument("--email", required=True)

    for name in ("grant-role", "revoke-role"):
        role = sub.add_parser(name)
        role.add_argument("--email", required=True)
        role.add_argument("--role", required=True)

    sub.add_parser("purge-sessions")
    sub.add_parser("seed-test-users")
    sub.add_parser("test-logins")

    return asyncio.run(_run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
