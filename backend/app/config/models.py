"""Tables of the config module. All of them live in the Postgres schema "config"."""

import datetime as dt
import uuid

from sqlalchemy import CheckConstraint, DateTime, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "config"


class ConfigBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class ConfigEntry(ConfigBase):
    """A value an admin changed. Without a row, the start value from `.env` applies."""

    __tablename__ = "entries"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The same text as in `.env`, already checked and normalized.
    value: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[uuid.UUID | None]
    changed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ConfigChange(ConfigBase):
    """One change of a value. Only appended: the runtime role may not update or delete rows.

    `changed_by` stays after the person is deleted, like `decided_by` of approvals (0024).
    """

    __tablename__ = "changes"
    __table_args__ = (CheckConstraint("action IN ('set', 'reset')", name="action"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(16))
    old_value: Mapped[str] = mapped_column(Text)
    new_value: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(index=True)
    changed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
