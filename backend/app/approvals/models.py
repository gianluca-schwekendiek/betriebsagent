"""Tables of the approvals module. All of them live in the Postgres schema "approvals"."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "approvals"


class ApprovalsBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class Approval(ApprovalsBase):
    """A proposed action and the decision about it. The proposal itself never changes."""

    __tablename__ = "approvals"
    __table_args__ = (
        UniqueConstraint("case_id", "run_no"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')", name="status"
        ),
        CheckConstraint(
            "(status = 'approved') = (approved_args IS NOT NULL)"
            " AND (status = 'approved') = (approved_fingerprint IS NOT NULL)"
            " AND (status = 'approved') = (execute_until IS NOT NULL)",
            name="approved_values",
        ),
        CheckConstraint(
            "(status IN ('approved', 'rejected')) = (decided_by IS NOT NULL)"
            " AND (decided_by IS NULL) = (decided_at IS NULL)",
            name="decision",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID]
    run_no: Mapped[int] = mapped_column(Integer)
    area: Mapped[str] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(64))
    action_version: Mapped[int] = mapped_column(Integer)
    system: Mapped[str] = mapped_column(String(64))
    proposed_args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fingerprint: Mapped[str] = mapped_column(String(64))
    # Written by the model and not checked.
    reason: Mapped[str] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    approved_args: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    approved_fingerprint: Mapped[str | None] = mapped_column(String(64))
    execute_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(index=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set once the case reflects the current state; cleared when that state changes again.
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Execution(ApprovalsBase):
    """The only execution of an approved action; the row exists before the external call.

    As long as it exists, the action is never executed again.
    """

    __tablename__ = "executions"
    __table_args__ = (
        CheckConstraint("outcome IN ('executed', 'not_executed', 'unknown')", name="outcome"),
        CheckConstraint(
            "(outcome IS NULL) = (outcome_code IS NULL)"
            " AND (outcome IS NULL) = (finished_at IS NULL)",
            name="finished",
        ),
        CheckConstraint("resolution IN ('executed', 'not_executed')", name="resolution"),
        CheckConstraint(
            "(resolution IS NULL) = (resolved_by IS NULL)"
            " AND (resolution IS NULL) = (resolved_at IS NULL)"
            " AND (resolution IS NULL) = (resolution_reason IS NULL)",
            name="resolved",
        ),
        CheckConstraint("resolution IS NULL OR outcome = 'unknown'", name="only_unknown_resolved"),
    )

    approval_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("approvals.approvals.id", ondelete="CASCADE"), primary_key=True
    )
    attempt_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Without a result by then, the outcome is unknown.
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(16))
    outcome_code: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What a person found in the external system after an unknown outcome.
    resolution: Mapped[str | None] = mapped_column(String(16))
    resolution_reason: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A result that arrived after the resolution; it never replaces the resolution.
    late_outcome: Mapped[str | None] = mapped_column(String(16))
    late_external_id: Mapped[str | None] = mapped_column(Text)
