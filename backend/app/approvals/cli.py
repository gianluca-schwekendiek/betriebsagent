"""Approvals from the command line: `python -m app.approvals.cli after-restore`.

Runs once after a restore, before api starts (docs/OPERATIONS.md, service restore-approvals):
pending approvals are cancelled, approved actions without an execution go to clarification.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence

from app.approvals.service import ApprovalService
from app.core.db import Database, database_url
from app.core.settings import get_settings


async def _after_restore() -> int:
    settings = get_settings()
    db = Database(database_url(settings))
    try:
        cancelled, unknown = await ApprovalService(db, settings).settle_after_restore()
    finally:
        await db.dispose()
    sys.stdout.write(
        f"after the restore: {cancelled} pending approvals cancelled,"
        f" {unknown} approved actions to clarify\n"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.approvals.cli")
    parser.add_argument("command", choices=["after-restore"])
    parser.parse_args(argv)
    return asyncio.run(_after_restore())


if __name__ == "__main__":
    sys.exit(main())
