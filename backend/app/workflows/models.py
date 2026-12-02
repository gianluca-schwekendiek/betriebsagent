"""Tables of the workflows module. All of them live in the Postgres schema "workflows"."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, Text, func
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
        CheckConstraint("task IN ('support', 'triage')", name="task"),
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
    # support: a test request from the form; triage: a message in a chat channel.
    task: Mapped[str] = mapped_column(String(16), server_default="support")
    # Earlier messages of the conversation as role and text, oldest first. Content: erased with the
    # case.
    history: Mapped[list[dict[str, str]] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
