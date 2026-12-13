"""Tables of the workflows module. All of them live in the Postgres schema "workflows"."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "workflows"


class WorkflowsBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class Case(WorkflowsBase):
    """One request and what became of it. Proposals and decisions belong to approvals.

    deleting: the content is already erased; only the workflow data is still being deleted.
    """

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'waiting', 'unclear', 'completed', 'needs_human', 'deleting')",
            name="status",
        ),
        CheckConstraint(
            "(status IN ('completed', 'needs_human')) = (closed_at IS NOT NULL)", name="closed"
        ),
        CheckConstraint("task IN ('support', 'triage', 'invoice', 'phone', 'mail')", name="task"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    area: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    # Why the case has this status, as a short code.
    code: Mapped[str | None] = mapped_column(String(64))
    requested_by: Mapped[uuid.UUID] = mapped_column(index=True)
    request_text: Mapped[str] = mapped_column(Text)
    answer_text: Mapped[str | None] = mapped_column(Text)
    # Knowledge sources the answer cites: label, source, external_id, title and heading.
    answer_sources: Mapped[list[dict[str, str]] | None] = mapped_column(JSONB)
    model: Mapped[str | None] = mapped_column(String(128))
    # The model the person chose (decision 0054); None: the task's model. `model` says which ran.
    requested_model: Mapped[str | None] = mapped_column(String(128))
    # support: a test request from the form; triage: a message in a chat channel; invoice: an
    # incoming invoice or the query about one; phone: a question of a caller (decision 0038).
    task: Mapped[str] = mapped_column(String(16), server_default="support")
    # Earlier messages of the conversation as role and text, oldest first. Content: erased with the
    # case.
    history: Mapped[list[dict[str, str]] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The case counts for the daily limit of the person who started it (decision 0064).
    counted: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)


class Invoice(WorkflowsBase):
    """The file of an incoming invoice and what was read and checked (milestone 6).

    Content from outside: erased with the case. The file is read only in the sandbox.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("source IN ('upload', 'mail')", name="source"),
        CheckConstraint("proposal IN ('book', 'query')", name="proposal"),
        # Supplier and number while a booking is proposed or done: the same invoice is never
        # proposed for booking twice at the same time.
        Index(
            "uq_invoices_booking_key",
            "booking_key",
            unique=True,
            postgresql_where=text("booking_key IS NOT NULL"),
        ),
    )

    case_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflows.cases.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(String(8))
    file_name: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    mail_message_id: Mapped[str | None] = mapped_column(String(64))
    mail_sender: Mapped[str | None] = mapped_column(String(254))
    # Results of the steps; None before a step ran.
    read_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    fields: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # xml, zugferd or model: where the fields come from.
    fields_source: Mapped[str | None] = mapped_column(String(16))
    supplier: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    order_total: Mapped[str | None] = mapped_column(String(32))
    issues: Mapped[list[str] | None] = mapped_column(JSONB)
    proposal: Mapped[str | None] = mapped_column(String(8))
    booking_key: Mapped[str | None] = mapped_column(String(160))
    # The case with the query to the supplier after a rejected booking.
    query_case_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MailCase(WorkflowsBase):
    """The mail a case of the task `mail` answers (decision 0060): its sender, so export and
    erasure find the case by the address. Content from outside: erased with the case."""

    __tablename__ = "mail_cases"

    case_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workflows.cases.id", ondelete="CASCADE"), primary_key=True
    )
    system: Mapped[str] = mapped_column(String(32))
    message_id: Mapped[str] = mapped_column(String(100))
    sender: Mapped[str] = mapped_column(String(254), index=True)
    # The sender check of the mailbox passed (decision 0063); only then a contact's level
    # `own` applies.
    authenticated: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)


class MailboxState(WorkflowsBase):
    """How far the agent's mailbox has been read: the number of the last message taken."""

    __tablename__ = "mailbox_state"

    system: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_message_id: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
