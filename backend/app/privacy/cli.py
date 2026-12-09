"""Retention, export and erasure for people: `python -m app.privacy.cli <command>`.

The running API deletes the data; `delete-person` waits for the result and only reports success
when every part is done. The export contains personal data: do not store it in the project.

A caller on the phone is found by the number (`--phone`): only its HMAC is stored, and each call
has its own pseudonym (decision 0038). A person named in TICKET_ASSIGNEES is found by the name
(`--assignee`); the erasure runs at once and does not touch the start value in `.env`.

Exit codes: 0 done, 1 unknown user or not finished yet, 2 invalid input or not confirmed.
"""

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Sequence

from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService
from app.channels.interface import HMAC_KEY, caller_hmac
from app.core.db import Database, database_url
from app.core.settings import Settings, get_settings
from app.knowledge.interface import SenderMails
from app.privacy.interface import (
    ARTICLES,
    CASES,
    MAILS,
    RETENTION_TYPES,
    SETTINGS_HISTORY,
    JobInfo,
    PrivacyService,
)
from app.workflows.interface import ConnectionService

_POLL_SECONDS = 1.0
# One list of people per ticket system (08.12.2026).
_ASSIGNEE_LISTS = "TICKET_ASSIGNEES, TICKET_ASSIGNEES_JIRA, TICKET_ASSIGNEES_ZAMMAD"
_NAME = {
    CASES: "closed cases",
    ARTICLES: "articles",
    SETTINGS_HISTORY: "history of the settings",
    MAILS: "closed mail cases",
}
_RULE = {
    CASES: "deleted {days} days after closing",
    ARTICLES: "versions deleted after {days} days, archived articles {days} days after archiving",
    SETTINGS_HISTORY: "entries deleted after {days} days",
    MAILS: "deleted {days} days after closing",
}


def _write(text: str) -> None:
    sys.stdout.write(text + "\n")


def _caller(settings: Settings, number: str) -> str | None:
    key = settings.read_secret(HMAC_KEY).get_secret_value().encode()
    return caller_hmac(key, number)


async def _export(service: PrivacyService, settings: Settings, args: argparse.Namespace) -> int:
    if args.assignee is not None:
        data = await service.export_assignee(args.assignee, settings)
        unknown = f"not named in {_ASSIGNEE_LISTS} or their history"
    elif args.phone is not None:
        found = _caller(settings, args.phone)
        if found is None:
            _write("invalid phone number")
            return 2
        data = await service.export_caller(found)
        unknown = "no call with consent from this number"
    else:
        # An account, a sender of mails to the agent's mailbox, or both (decision 0060).
        data = await service.export_person(args.email)
        unknown = "unknown user or mail sender"
    if data is None:
        _write(unknown)
        return 1
    _write(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    return 0


async def _wait(service: PrivacyService, jobs: list[JobInfo], wait_seconds: float) -> int:
    for job in jobs:
        _write(f"erasure job {job.id}")
    deadline = time.monotonic() + wait_seconds
    pending: list[JobInfo | None] = list(jobs)
    while True:
        pending = [job for job in pending if job is None or job.status != "done"]
        if not pending or time.monotonic() >= deadline:
            break
        await asyncio.sleep(_POLL_SECONDS)
        pending = [await service.get_job(job.id) if job is not None else None for job in pending]
    if not pending:
        _write("deleted")
        return 0
    first = pending[0]
    reason = first.code if first is not None and first.code is not None else "still running"
    _write(f"not finished yet ({reason}); the API continues the job while it is running")
    return 1


async def _delete_assignee(service: PrivacyService, settings: Settings, name: str) -> int:
    result = await service.erase_assignee(name, settings)
    if not result.removed_from_current and result.history_entries == 0:
        if result.in_start_value:
            _write(
                f"named only in the start value: remove the person from {_ASSIGNEE_LISTS} in .env"
            )
            return 1
        _write(f"not named in {_ASSIGNEE_LISTS} or their history")
        return 1
    current = "removed" if result.removed_from_current else "not named"
    _write(f"current value: {current}; history entries changed: {result.history_entries}")
    if result.in_start_value:
        _write("the start value in .env still names the person: remove it there as well")
    _write("deleted")
    return 0


async def _delete(service: PrivacyService, settings: Settings, args: argparse.Namespace) -> int:
    if args.assignee is not None:
        return await _delete_assignee(service, settings, args.assignee)
    if args.phone is not None:
        found = _caller(settings, args.phone)
        if found is None:
            _write("invalid phone number")
            return 2
        jobs = await service.request_caller_erasure(found)
        if not jobs:
            _write("no call with consent from this number")
            return 1
        return await _wait(service, jobs, args.wait_seconds)
    account = await service.request_erasure(args.email)
    sender = await service.request_mail_erasure(args.email)
    jobs = [job for job in (account, sender) if job is not None]
    if not jobs:
        _write("unknown user or mail sender")
        return 1
    if sender is not None:
        # The app does not write to the mailbox itself without an approval (decision 0060).
        _write("delete the mails of this sender in the mailbox itself as well")
    return await _wait(service, jobs, args.wait_seconds)


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    db = Database(database_url(settings))
    approvals = ApprovalService(db, settings)
    # The mails of a sender in the index, in every set-up mailbox (decision 0060).
    mails = SenderMails(db, settings, ConnectionService(db, settings).available_systems)
    service = PrivacyService(db, AuthService(db, settings), AuditService(db), approvals, mails)
    try:
        match args.command:
            case "export-person":
                return await _export(service, settings, args)
            case "delete-person":
                if not args.yes:
                    _write("refusing to delete without --yes")
                    return 2
                return await _delete(service, settings, args)
            case "set-retention":
                await service.set_retention_days(args.days, data_type=args.type)
        for data_type in RETENTION_TYPES:
            days = await service.get_retention_days(data_type)
            rule = "no automatic deletion" if days is None else _RULE[data_type].format(days=days)
            _write(f"{_NAME[data_type]}: {rule}")
        return 0
    finally:
        await db.dispose()


def _days(value: str) -> int:
    days = int(value)
    if days < 1:
        msg = "must be at least 1"
        raise argparse.ArgumentTypeError(msg)
    return days


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.privacy.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("export-person", "delete-person"):
        who = sub.add_parser(name).add_mutually_exclusive_group(required=True)
        who.add_argument("--email")
        who.add_argument("--phone", help="the caller's number, e.g. +49 30 1234567")
        who.add_argument("--assignee", help="a person of TICKET_ASSIGNEES, by name (decision 0049)")
    delete = sub.choices["delete-person"]
    delete.add_argument("--yes", action="store_true")
    delete.add_argument("--wait-seconds", type=float, default=60.0)
    sub.add_parser("show-retention")
    retention = sub.add_parser("set-retention")
    # Without --type the closed cases, as before (decision 0049).
    retention.add_argument("--type", choices=RETENTION_TYPES, default=CASES)
    period = retention.add_mutually_exclusive_group(required=True)
    period.add_argument("--days", type=_days)
    period.add_argument("--none", dest="days", action="store_const", const=None)
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
