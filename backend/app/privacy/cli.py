"""Retention, export and erasure for people: `python -m app.privacy.cli <command>`.

The running API deletes the data; `delete-person` waits for the result and only reports success
when every part is done. The export contains personal data: do not store it in the project.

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
from app.core.db import Database, database_url
from app.core.settings import get_settings
from app.privacy.interface import JobInfo, PrivacyService

_POLL_SECONDS = 1.0


def _write(text: str) -> None:
    sys.stdout.write(text + "\n")


async def _export(service: PrivacyService, email: str) -> int:
    data = await service.export_person(email)
    if data is None:
        _write("unknown user")
        return 1
    _write(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    return 0


async def _delete(service: PrivacyService, email: str, wait_seconds: float) -> int:
    job: JobInfo | None = await service.request_erasure(email)
    if job is None:
        _write("unknown user")
        return 1
    _write(f"erasure job {job.id}")
    deadline = time.monotonic() + wait_seconds
    while job is not None and job.status != "done" and time.monotonic() < deadline:
        await asyncio.sleep(_POLL_SECONDS)
        job = await service.get_job(job.id)
    if job is not None and job.status == "done":
        _write("deleted")
        return 0
    reason = job.code if job is not None and job.code is not None else "still running"
    _write(f"not finished yet ({reason}); the API continues the job while it is running")
    return 1


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    db = Database(database_url(settings))
    approvals = ApprovalService(db, settings)
    service = PrivacyService(db, AuthService(db, settings), AuditService(db), approvals)
    try:
        match args.command:
            case "export-person":
                return await _export(service, args.email)
            case "delete-person":
                if not args.yes:
                    _write("refusing to delete without --yes")
                    return 2
                return await _delete(service, args.email, args.wait_seconds)
            case "set-retention":
                await service.set_retention_days(args.days)
        days = await service.get_retention_days()
        rule = "no automatic deletion" if days is None else f"deleted {days} days after closing"
        _write(f"closed cases: {rule}")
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
        sub.add_parser(name).add_argument("--email", required=True)
    delete = sub.choices["delete-person"]
    delete.add_argument("--yes", action="store_true")
    delete.add_argument("--wait-seconds", type=float, default=60.0)
    sub.add_parser("show-retention")
    period = sub.add_parser("set-retention").add_mutually_exclusive_group(required=True)
    period.add_argument("--days", type=_days)
    period.add_argument("--none", dest="days", action="store_const", const=None)
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
