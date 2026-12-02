"""Separate process for test_crash_recovery.py: the real workflow runtime with DBOS.

CRASH_AT names the point where the process kills itself with SIGKILL. Such points exist only
here, not in the application. Without CRASH_AT, it runs until SIGTERM.
"""

import asyncio
import os
import signal
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from app.approvals.interface import ApprovalService
from app.core.db import Database, database_url
from app.core.logging import configure_logging
from app.core.settings import Settings
from app.workflows.interface import WorkflowRuntime, create_engine
from tests.integration.fakes import FakeModel


def _die() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def _before(target: object, method: str) -> None:
    async def die(*_args: Any, **_options: Any) -> None:
        _die()

    setattr(target, method, die)


def _after(target: object, method: str) -> None:
    original: Callable[..., Awaitable[Any]] = getattr(target, method)

    async def run_and_die(*args: Any, **options: Any) -> None:
        await original(*args, **options)
        _die()

    setattr(target, method, run_and_die)


def _install(
    point: str, runtime: WorkflowRuntime, approvals: ApprovalService, model: FakeModel
) -> None:
    executor = runtime._executor
    points: dict[str, Callable[[], None]] = {
        # Proposal
        "case_found": lambda: _before(runtime, "_dispatch_case"),
        "agent_running": lambda: _before(model, "run"),
        "model_responded": lambda: _before(runtime.cases, "_save_result"),
        "proposal_saved": lambda: _after(runtime.cases, "_save_result"),
        # Decision
        "decision_found": lambda: _before(runtime, "_dispatch_approval"),
        "workflow_started": lambda: _before(runtime, "_wait_until_ready"),
        "before_claim": lambda: _before(runtime, "_execute_once"),
        # External write
        "claimed": lambda: _before(executor, "perform"),
        "response_received": lambda: _after(executor, "perform"),
        "result_saved": lambda: _after(approvals, "_store_result"),
        # The workflow calls wake() after its last step is stored.
        "step_stored": lambda: setattr(runtime, "wake", _die),
        "before_settle": lambda: _before(runtime.cases, "settle"),
    }
    points[point]()


def _report_started() -> None:
    Path(os.environ["STARTED_FILE"]).touch()


def _report_first_round(runtime: WorkflowRuntime) -> None:
    """Create a file after the first complete round of the dispatcher."""
    dispatch_once = runtime.dispatch_once

    async def dispatch_and_report() -> None:
        await dispatch_once()
        _report_started()

    setattr(runtime, "dispatch_once", dispatch_and_report)  # noqa: B010


async def main() -> None:
    configure_logging()
    settings = Settings()
    database = Database(database_url(settings))
    approvals, model = ApprovalService(database, settings), FakeModel()
    runtime = WorkflowRuntime(database, settings, approvals, model, create_engine(settings))
    _report_first_round(runtime)
    point = os.environ.get("CRASH_AT")
    if point:
        _install(point, runtime, approvals, model)
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    await runtime.start()
    await stop.wait()
    await runtime.stop()
    await database.dispose()


if __name__ == "__main__":
    asyncio.run(main())
