"""benchmark: stored runs of the test sets and their results (milestone 8)

Revision ID: 0015_benchmark
Revises: 0014_dashboard
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_benchmark"
down_revision: str | Sequence[str] | None = "0014_dashboard"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "benchmark"


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS benchmark"))
    op.create_table(
        "runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("test_set", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("task", sa.String(length=16), nullable=False),
        sa.Column("prompt_version", sa.String(length=16), nullable=False),
        sa.Column("judge_model", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=True),
        sa.Column("started_at", _ts(), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", _ts(), nullable=True),
        sa.Column("cases_total", sa.Integer(), nullable=False),
        sa.Column("cases_done", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_usd", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("eur_per_usd", sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column("quality_pct", sa.Numeric(precision=5, scale=1), nullable=True),
        sa.Column("tool_success_pct", sa.Numeric(precision=5, scale=1), nullable=True),
        sa.Column("latency_p50_ms", sa.Integer(), nullable=True),
        sa.Column("latency_p95_ms", sa.Integer(), nullable=True),
        sa.Column("cost_per_case_eur", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("judge_cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'cost_limit', 'failed')",
            name=op.f("ck_runs_status"),
        ),
        sa.CheckConstraint(
            "test_set IN ('wissen', 'werkzeuge', 'rechnungen', 'telefon')",
            name=op.f("ck_runs_test_set"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
        schema=SCHEMA,
    )
    op.create_index(op.f("ix_runs_test_set"), "runs", ["test_set"], schema=SCHEMA)
    op.create_index(op.f("ix_runs_started_at"), "runs", ["started_at"], schema=SCHEMA)
    op.create_table(
        "results",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.String(length=16), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("detail", sa.String(length=300), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["run_id"],
            [f"{SCHEMA}.runs.id"],
            name=op.f("fk_results_run_id_runs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id", "case_id", name=op.f("pk_results")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("results", schema=SCHEMA)
    op.drop_index(op.f("ix_runs_started_at"), table_name="runs", schema=SCHEMA)
    op.drop_index(op.f("ix_runs_test_set"), table_name="runs", schema=SCHEMA)
    op.drop_table("runs", schema=SCHEMA)
    op.execute(sa.text("DROP SCHEMA IF EXISTS benchmark"))
