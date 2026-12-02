"""Tables of the audit module. All of them live in the Postgres schema "audit"."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "audit"


class AuditBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class CaseEvent(AuditBase):
    """One step of a case.

    Append-only: a trigger (see the migration) rejects UPDATE, DELETE and TRUNCATE. Rows can never
    be erased, so there is no column for content; the checks only allow short technical names.
    """

    __tablename__ = "case_events"
    __table_args__ = (
        CheckConstraint("actor IN ('user', 'agent', 'system')", name="actor"),
        CheckConstraint("(actor = 'user') = (actor_user_id IS NOT NULL)", name="actor_user"),
        CheckConstraint(r"kind ~ '^[a-z_]+\.[a-z_]+$'", name="kind_format"),
        CheckConstraint("area ~ '^[a-z_]+$'", name="area_format"),
        CheckConstraint("code ~ '^[a-z0-9_]+$'", name="code_format"),
        CheckConstraint("tool ~ '^[a-z0-9_]+$'", name="tool_format"),
        CheckConstraint("model ~ '^[A-Za-z0-9._:-]+$'", name="model_format"),
    )

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(unique=True)
    case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    area: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(16))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    approval_id: Mapped[uuid.UUID | None]
    code: Mapped[str | None] = mapped_column(String(64))
    tool: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(128))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # Estimate in USD; unknown costs are NULL, never 0.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # Indexed for the daily cost limit, which sums the model calls of the current day.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
