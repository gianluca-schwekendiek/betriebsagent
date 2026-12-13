"""Tables of the contacts module. All of them live in the Postgres schema "contacts"."""

import datetime as dt
import uuid

from sqlalchemy import CheckConstraint, DateTime, Integer, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "contacts"


class ContactsBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class ContactEntry(ContactsBase):
    """What the agent may use for the mails of one address or domain (decision 0063). Without an
    entry, a sender gets public knowledge only.

    Personal data, if `pattern` is an address: part of the export and the erasure per person.
    """

    __tablename__ = "entries"
    __table_args__ = (
        CheckConstraint("level IN ('blocked', 'public', 'own')", name="level"),
        CheckConstraint("(level = 'own') = (customer_id IS NOT NULL)", name="customer"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # `name@kunde.de` or `@kunde.de`, in lower case.
    pattern: Mapped[str] = mapped_column(String(254), unique=True)
    level: Mapped[str] = mapped_column(String(16))
    customer_id: Mapped[str | None] = mapped_column(String(64))
    customer_name: Mapped[str | None] = mapped_column(String(200))
    # Counts every change: a save names the version the page showed.
    version: Mapped[int] = mapped_column(Integer, default=1)
    changed_by: Mapped[uuid.UUID | None]
    changed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ContactChange(ContactsBase):
    """One change of an entry, shown as the history of the page. The app only appends rows; the
    erasure per person deletes those of the person's address.

    `changed_by` stays after the person is deleted, like `decided_by` of approvals (0024).
    """

    __tablename__ = "changes"
    __table_args__ = (CheckConstraint("action IN ('create', 'update', 'delete')", name="action"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    pattern: Mapped[str] = mapped_column(String(254), index=True)
    action: Mapped[str] = mapped_column(String(16))
    old_level: Mapped[str | None] = mapped_column(String(16))
    new_level: Mapped[str | None] = mapped_column(String(16))
    old_customer_id: Mapped[str | None] = mapped_column(String(64))
    new_customer_id: Mapped[str | None] = mapped_column(String(64))
    changed_by: Mapped[uuid.UUID | None] = mapped_column(index=True)
    changed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
