"""Separate process for test_approvals.py: executes one approved action after a start signal.

Usage: python -m tests.integration.execute_probe <approval_id> <file>. It prints "ready", waits for
a line on stdin and then prints the outcome. Every external call adds a line to the file.
"""

import asyncio
import sys
import uuid
from pathlib import Path

from sqlalchemy import text

from app.approvals.interface import ApprovalService, ApprovedAction, PerformResult
from app.core.db import Database, database_url
from app.core.settings import Settings


def _add_call(file: Path) -> None:
    with file.open("a", encoding="utf-8") as calls:
        calls.write("call\n")


async def main(approval_id: uuid.UUID, file: Path) -> None:
    settings = Settings()
    database = Database(database_url(settings))
    approvals = ApprovalService(database, settings)

    async def perform(_action: ApprovedAction) -> PerformResult:
        _add_call(file)
        await asyncio.sleep(0.5)
        return PerformResult(outcome="executed", code="ok", external_id="T-1")

    async with database.transaction() as session:
        await session.execute(text("SELECT 1"))
    sys.stdout.write("ready\n")
    sys.stdout.flush()
    await asyncio.to_thread(sys.stdin.readline)
    sys.stdout.write(f"{await approvals.execute_once(approval_id, perform)}\n")
    await database.dispose()


if __name__ == "__main__":
    asyncio.run(main(uuid.UUID(sys.argv[1]), Path(sys.argv[2])))
