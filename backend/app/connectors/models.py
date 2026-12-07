"""Tables of the connectors module. All of them live in the Postgres schema "connectors"."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "connectors"


class ConnectorsBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class PipelineStatus(ConnectorsBase):
    """The last call of one pipeline (system and direction), overwritten on every call.

    Only times, codes and counts, never content. `failures` counts failed calls since
    `failures_since`; the count starts again with the first failure after a day.
    """

    __tablename__ = "pipeline_status"
    __table_args__ = (
        CheckConstraint("direction IN ('read', 'write')", name="direction"),
        CheckConstraint("code ~ '^[a-z0-9_]+$'", name="code_format"),
    )

    system: Mapped[str] = mapped_column(String(32), primary_key=True)
    direction: Mapped[str] = mapped_column(String(8), primary_key=True)
    last_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    code: Mapped[str] = mapped_column(String(32))
    duration_ms: Mapped[int] = mapped_column(Integer)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(32))
    failures: Mapped[int] = mapped_column(Integer, server_default="0")
    failures_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Connection(ConnectorsBase):
    """A system an admin connected on the page Pipelines (decision 0053): the current state.

    Never a credential: those go once through the app into n8n. `site` is the address of the
    system, `code` the result of the last connect or test.
    """

    __tablename__ = "connections"
    __table_args__ = (
        CheckConstraint("status IN ('connected', 'failed', 'disconnected')", name="status"),
        CheckConstraint("code IS NULL OR code ~ '^[a-z0-9_]+$'", name="code_format"),
    )

    system: Mapped[str] = mapped_column(String(32), primary_key=True)
    site: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(32))
    changed_by: Mapped[uuid.UUID | None]
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ConnectionChange(ConnectorsBase):
    """One connect or disconnect. Only appended: the runtime role may not update or delete rows.
    `changed_by` stays after the person is deleted, like `decided_by` of approvals (0024).
    """

    __tablename__ = "connection_changes"
    __table_args__ = (
        CheckConstraint("action IN ('connect', 'disconnect')", name="action"),
        CheckConstraint("code IS NULL OR code ~ '^[a-z0-9_]+$'", name="code_format"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    system: Mapped[str] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(16))
    site: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(32))
    changed_by: Mapped[uuid.UUID | None] = mapped_column(index=True)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
