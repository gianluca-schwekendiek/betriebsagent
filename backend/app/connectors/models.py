"""Tables of the connectors module. All of them live in the Postgres schema "connectors"."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String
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
