"""User administration from the command line: `python -m app.auth.cli <command>`."""

import argparse
import asyncio
import getpass
import json
import sys
from collections.abc import Awaitable, Callable

from app.auth.service import TEST_USERS, AuthService
from app.auth.types import AuthError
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


async def _create_user(service: AuthService, _settings: Settings, args: argparse.Namespace) -> int:
    password = _read_password(from_stdin=args.password_stdin)
    user_id = await service.create_user(
        args.email, args.name, password, tuple(args.role), tuple(args.area)
    )
    _write(f"created user {user_id}")
    return 0


async def _set_password(service: AuthService, _settings: Settings, args: argparse.Namespace) -> int:
    ok = await service.set_password(args.email, _read_password(from_stdin=args.password_stdin))
    return _report(ok=ok, message="password set")


async def _reset_second_factor(
    service: AuthService, _settings: Settings, args: argparse.Namespace
) -> int:
    return _report(ok=await service.reset_second_factor(args.email), message="second factor reset")


async def _export_person(
    service: AuthService, _settings: Settings, args: argparse.Namespace
) -> int:
    data = await service.export_person(args.email)
    if data is not None:
        _write(json.dumps(data, ensure_ascii=False, indent=2))
    return _report(ok=data is not None, message="export complete")


async def _delete_person(
    service: AuthService, _settings: Settings, args: argparse.Namespace
) -> int:
    if not args.yes:
        _write("refusing to delete without --yes")
        return 2
    return _report(ok=await service.delete_person(args.email), message="deleted")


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
    return 0


HANDLERS: dict[str, Handler] = {
    "create-user": _create_user,
    "set-password": _set_password,
    "reset-second-factor": _reset_second_factor,
    "export-person": _export_person,
    "delete-person": _delete_person,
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

    for name in ("reset-second-factor", "export-person"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--email", required=True)

    delete = sub.add_parser("delete-person")
    delete.add_argument("--email", required=True)
    delete.add_argument("--yes", action="store_true")

    sub.add_parser("purge-sessions")
    sub.add_parser("seed-test-users")
    sub.add_parser("test-logins")

    return asyncio.run(_run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
