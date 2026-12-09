"""workflows, knowledge, privacy: export and erasure for senders of mails (decision 0060)

- `workflows.mail_cases`: the sender of each case of the task `mail`, so it can be found.
- `knowledge.mail_exclusions`: HMACs of erased senders; their mails stay out of the index.
- `privacy.erasure_jobs.mail_sender`: a job for a sender of mails holds the address until done.
- `privacy.retention_rules`: the period `mails` for closed cases of the task `mail`, off at first.

Revision ID: 0029_mail_privacy
Revises: 0028_mail_task
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029_mail_privacy"
down_revision: str | Sequence[str] | None = "0028_mail_task"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PRIVACY = "privacy"


def upgrade() -> None:
    op.create_table(
        "mail_cases",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("system", sa.String(length=32), nullable=False),
        sa.Column("message_id", sa.String(length=100), nullable=False),
        sa.Column("sender", sa.String(length=254), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["workflows.cases.id"],
            name=op.f("fk_mail_cases_case_id_cases"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("case_id", name=op.f("pk_mail_cases")),
        schema="workflows",
    )
    op.create_index(
        op.f("ix_mail_cases_sender"), "mail_cases", ["sender"], unique=False, schema="workflows"
    )
    op.create_table(
        "mail_exclusions",
        sa.Column("sender_hmac", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("sender_hmac", name=op.f("pk_mail_exclusions")),
        schema="knowledge",
    )
    op.add_column(
        "erasure_jobs",
        sa.Column("mail_sender", sa.String(length=254), nullable=True),
        schema=PRIVACY,
    )
    op.create_unique_constraint(
        op.f("uq_erasure_jobs_mail_sender"), "erasure_jobs", ["mail_sender"], schema=PRIVACY
    )
    op.drop_constraint(op.f("ck_erasure_jobs_user"), "erasure_jobs", schema=PRIVACY)
    op.create_check_constraint(
        op.f("ck_erasure_jobs_user"),
        "erasure_jobs",
        "(status = 'done') = (user_id IS NULL AND mail_sender IS NULL)",
        schema=PRIVACY,
    )
    op.create_check_constraint(
        op.f("ck_erasure_jobs_subject"),
        "erasure_jobs",
        "user_id IS NULL OR mail_sender IS NULL",
        schema=PRIVACY,
    )
    rules = sa.table("retention_rules", sa.column("data_type"), schema=PRIVACY)
    op.bulk_insert(rules, [{"data_type": "mails"}])


def downgrade() -> None:
    """Open jobs of mail senders go: the older code knows no such job."""
    op.execute(sa.text("DELETE FROM privacy.retention_rules WHERE data_type = 'mails'"))
    op.execute(sa.text("DELETE FROM privacy.erasure_jobs WHERE mail_sender IS NOT NULL"))
    op.drop_constraint(op.f("ck_erasure_jobs_subject"), "erasure_jobs", schema=PRIVACY)
    op.drop_constraint(op.f("ck_erasure_jobs_user"), "erasure_jobs", schema=PRIVACY)
    op.create_check_constraint(
        op.f("ck_erasure_jobs_user"),
        "erasure_jobs",
        "(status = 'done') = (user_id IS NULL)",
        schema=PRIVACY,
    )
    op.drop_constraint(
        op.f("uq_erasure_jobs_mail_sender"), "erasure_jobs", schema=PRIVACY, type_="unique"
    )
    op.drop_column("erasure_jobs", "mail_sender", schema=PRIVACY)
    op.drop_table("mail_exclusions", schema="knowledge")
    op.drop_index(op.f("ix_mail_cases_sender"), table_name="mail_cases", schema="workflows")
    op.drop_table("mail_cases", schema="workflows")
