"""Tables of the benchmark module. All of them live in the Postgres schema "benchmark".

The test sets are files in data/benchmark (fictional test data); a run stores its measurements
and, for the sample by hand, the answers to the test questions.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "benchmark"


class BenchmarkBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class Run(BenchmarkBase):
    """One test set against one model. The figures are set when the run ends."""

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(
            "test_set IN ('wissen', 'werkzeuge', 'rechnungen', 'telefon')", name="test_set"
        ),
        CheckConstraint(
            "status IN ('running', 'completed', 'cost_limit', 'failed')", name="status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    test_set: Mapped[str] = mapped_column(String(16), index=True)
    model: Mapped[str] = mapped_column(String(128))
    task: Mapped[str] = mapped_column(String(16))
    prompt_version: Mapped[str] = mapped_column(String(16))
    judge_model: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cases_total: Mapped[int] = mapped_column(Integer)
    cases_done: Mapped[int] = mapped_column(Integer, server_default="0")
    max_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    eur_per_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    # The five figures of the plan; None if they do not apply to the test set.
    quality_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    tool_success_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    latency_p50_ms: Mapped[int | None] = mapped_column(Integer)
    latency_p95_ms: Mapped[int | None] = mapped_column(Integer)
    cost_per_case_eur: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # Costs of the model under test and of the judge, in USD as estimated.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    judge_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))


class Result(BenchmarkBase):
    """One case of a run. `answer` is the answer to a fictional test question, for the sample."""

    __tablename__ = "results"

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), primary_key=True
    )
    case_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    ok: Mapped[bool] = mapped_column(Boolean)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    outcome: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(String(300))
    latency_ms: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    answer: Mapped[str | None] = mapped_column(Text)
