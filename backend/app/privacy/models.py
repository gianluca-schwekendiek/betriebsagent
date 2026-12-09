"""Tables of the privacy module. All of them live in the Postgres schema "privacy"."""

import datetime as dt
import uuid

from sqlalchemy import CheckConstraint, Date, DateTime, Integer, String, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "privacy"


class PrivacyBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class RetentionRule(PrivacyBase):
    """How long closed data of one type is kept. NULL: no automatic deletion."""

    __tablename__ = "retention_rules"
    __table_args__ = (CheckConstraint("days >= 1", name="days"),)

    data_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    days: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RetentionRun(PrivacyBase):
    """One deletion run per day. Without `finished_at`, it is repeated."""

    __tablename__ = "retention_runs"

    run_date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_cases: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    blocked_cases: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    deleted_sessions: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # Decision 0049: deleted versions of articles and entries in the history of the settings.
    deleted_article_versions: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    deleted_setting_changes: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )


class ErasureJob(PrivacyBase):
    """The deletion of a person, continued by the API after a crash. Contains no e-mail address,
    except for a sender of mails (decision 0060) until the job is done.

    open: data is still being deleted (`code` says if something blocks it)
    deleting_account: only the account is left
    done: everything is deleted, also the user ID in this row
    """

    __tablename__ = "erasure_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'deleting_account', 'done')", name="status"),
        CheckConstraint(
            "(status = 'done') = (user_id IS NULL AND mail_sender IS NULL)", name="user"
        ),
        # A job is for one account or one sender of mails, never both (decision 0060).
        CheckConstraint("user_id IS NULL OR mail_sender IS NULL", name="subject"),
        CheckConstraint("(status = 'done') = (finished_at IS NOT NULL)", name="finished"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    # Decision 0060: the address of a sender of mails, in lower case, until the job is done.
    mail_sender: Mapped[str | None] = mapped_column(String(254), unique=True)
    status: Mapped[str] = mapped_column(String(32), default="open")
    code: Mapped[str | None] = mapped_column(String(64))
    requested_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
