"""State of the pipelines for the dashboard (decision 0040): the last call of each pipeline.

The runtime of the app turns recording on; scripts and tests without it record nothing. A failure
to record is logged and never changes the outcome of the call itself.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import ClassVar, Final, Protocol

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.connectors.errors import (
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    WriteNotExecutedError,
    WriteOutcomeUnknownError,
)
from app.connectors.models import PipelineStatus
from app.core.db import Database

log = logging.getLogger("app.connectors")

OK: Final = "ok"
# A missing object is an answer of the pipeline, not a failure of it.
_NOT_FAILURES: Final = frozenset({OK, "not_found"})
_FAILURE_WINDOW: Final = timedelta(days=1)
# Longer waits for the database leave a gap in the status, never a delay of a call.
_RECORD_SECONDS: Final = 2.0


def outcome_code(error: ConnectorError) -> str:
    """A short code for the dashboard; the most specific class first."""
    if isinstance(error, NotFoundError):
        return "not_found"
    if isinstance(error, InvalidRequestError):
        return "invalid_request"
    if isinstance(error, WriteNotExecutedError):
        return "not_executed"
    if isinstance(error, WriteOutcomeUnknownError):
        return "outcome_unknown"
    return "pipeline_error"


@dataclass(frozen=True, slots=True, kw_only=True)
class PipelineInfo:
    """One pipeline as the dashboard shows it. `failures` counts only the last day."""

    system: str
    direction: str
    last_run_at: datetime
    code: str
    duration_ms: int
    last_ok_at: datetime | None
    last_error_at: datetime | None
    last_error_code: str | None
    failures: int
    failures_since: datetime | None


class PipelineStatusStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def record(self, system: str, direction: str, code: str, duration_ms: int) -> None:
        failed = code not in _NOT_FAILURES
        now = func.now()
        table = PipelineStatus.__table__
        statement = insert(PipelineStatus).values(
            system=system,
            direction=direction,
            last_run_at=now,
            code=code,
            duration_ms=duration_ms,
            last_ok_at=None if failed else now,
            last_error_at=now if failed else None,
            last_error_code=code if failed else None,
            failures=1 if failed else 0,
            failures_since=now if failed else None,
        )
        new = statement.excluded
        values: dict[str, object] = {
            "last_run_at": new.last_run_at,
            "code": new.code,
            "duration_ms": new.duration_ms,
        }
        if failed:
            restart = or_(
                table.c.failures_since.is_(None),
                table.c.failures_since < now - _FAILURE_WINDOW,
            )
            values |= {
                "last_error_at": new.last_error_at,
                "last_error_code": new.last_error_code,
                "failures": case((restart, 1), else_=table.c.failures + 1),
                "failures_since": case((restart, new.failures_since), else_=table.c.failures_since),
            }
        else:
            values["last_ok_at"] = new.last_ok_at
        async with self._db.transaction() as s:
            await s.execute(
                statement.on_conflict_do_update(index_elements=["system", "direction"], set_=values)
            )

    async def list_status(self) -> list[PipelineInfo]:
        async with self._db.transaction() as s:
            now: datetime = (await s.execute(select(func.now()))).scalar_one()
            rows = await s.scalars(
                select(PipelineStatus).order_by(PipelineStatus.system, PipelineStatus.direction)
            )
            infos = []
            for row in rows:
                # Failures count while the last one is less than a day old; the count itself
                # starts again with the first failure after a day without one.
                recent = (
                    row.last_error_at is not None and row.last_error_at >= now - _FAILURE_WINDOW
                )
                infos.append(
                    PipelineInfo(
                        system=row.system,
                        direction=row.direction,
                        last_run_at=row.last_run_at,
                        code=row.code,
                        duration_ms=row.duration_ms,
                        last_ok_at=row.last_ok_at,
                        last_error_at=row.last_error_at,
                        last_error_code=row.last_error_code,
                        failures=row.failures if recent else 0,
                        failures_since=row.failures_since if recent else None,
                    )
                )
            return infos


class StatusRecorder(Protocol):
    async def record(self, system: str, direction: str, code: str, duration_ms: int) -> None: ...


class _Recorder:
    """Holds the store of the running app; None outside of it."""

    store: StatusRecorder | None = None
    pending: ClassVar[set[asyncio.Task[None]]] = set()


def enable_recording(store: StatusRecorder) -> None:
    _Recorder.store = store


def disable_recording() -> None:
    _Recorder.store = None


async def _record(
    store: StatusRecorder, system: str, direction: str, code: str, duration_ms: int
) -> None:
    try:
        async with asyncio.timeout(_RECORD_SECONDS):
            await store.record(system, direction, code, duration_ms)
    except Exception as exc:  # the call itself has its outcome already
        log.warning("pipeline status not recorded error=%s", type(exc).__name__)


def observe(system: str, direction: str, code: str, duration_ms: int) -> None:
    """Records in the background: a write waits for nothing after the answer of its pipeline,
    so a slow database can never turn a written ticket into an unclear outcome."""
    store = _Recorder.store
    if store is None:
        return
    task = asyncio.get_running_loop().create_task(
        _record(store, system, direction, code, duration_ms)
    )
    _Recorder.pending.add(task)
    task.add_done_callback(_Recorder.pending.discard)


async def flush_recording() -> None:
    """Waits for recordings still running, when the runtime stops and in tests."""
    if _Recorder.pending:
        await asyncio.gather(*_Recorder.pending, return_exceptions=True)
