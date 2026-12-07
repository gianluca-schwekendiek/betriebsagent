"""Tables of the channels module. All of them live in the Postgres schema "channels"."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "channels"


class ChannelsBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class Conversation(ChannelsBase):
    """A conversation of exactly one person in one channel. Its content is personal data."""

    __tablename__ = "conversations"
    __table_args__ = (CheckConstraint("channel IN ('web', 'slack', 'phone')", name="channel"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(16))
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    area: Mapped[str] = mapped_column(String(32))
    # Where the conversation lives in the channel, for example a Slack thread; unique per channel.
    external_ref: Mapped[str | None] = mapped_column(String(200), unique=True)
    title: Mapped[str] = mapped_column(Text)
    # The model the person chose for this chat, last set with a message (decision 0054); None:
    # the task's model. Only the web chat offers a choice.
    model: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Message(ChannelsBase):
    """One message. A message of the person starts a case; the agent's messages report on it.

    `reported` is the last state of the case that has been answered, `settled` says that nothing
    follows any more. Agent messages for Slack are sent until `delivered_at` is set.
    """

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'agent')", name="role"),
        CheckConstraint("kind ~ '^[a-z_]+$'", name="kind_format"),
        UniqueConstraint("conversation_id", "external_ts", name="uq_messages_external_ts"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(8))
    kind: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    # Knowledge sources of an answer: label, title, heading and source.
    sources: Mapped[list[dict[str, str]] | None] = mapped_column(JSONB)
    case_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    approval_id: Mapped[uuid.UUID | None]
    # Replies the model wrote (answer, proposal, its own hand-over): the model of the run.
    model: Mapped[str | None] = mapped_column(String(128))
    reported: Mapped[str | None] = mapped_column(String(80))
    settled: Mapped[bool] = mapped_column(Boolean, server_default="false", index=True)
    # Slack: the timestamp of the message in its channel, also against duplicate events.
    external_ts: Mapped[str | None] = mapped_column(String(32))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SlackLink(ChannelsBase):
    """Which Slack account belongs to which person, one each way, linked by code."""

    __tablename__ = "slack_links"
    __table_args__ = (
        UniqueConstraint("team_id", "slack_user_id", name="uq_slack_links_slack_user"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    slack_user_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SlackLinkCode(ChannelsBase):
    """A code for linking, valid once and only briefly. Only its hash is stored."""

    __tablename__ = "slack_link_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PhoneCall(ChannelsBase):
    """One call over sipgate Flow (decision 0038) and where it stands.

    Until the caller agrees, the row holds the state only, no content. The caller's number is never
    stored: only its HMAC, after the consent, for export and deletion per number. The owner is a
    pseudonym of this call; the conversation holds the transcript.
    """

    __tablename__ = "phone_calls"
    __table_args__ = (
        CheckConstraint(
            "state IN ('consent', 'talking', 'waiting', 'transfer', 'transferring', 'closing', "
            "'ended')",
            name="state",
        ),
    )

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[str] = mapped_column(String(16))
    # Questions without an answer in a row: the consent question, or silence while talking.
    retries: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    # Hold lines while the caller waits for the current answer.
    hold_lines: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    questions: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    owner_id: Mapped[uuid.UUID | None]
    caller_hmac: Mapped[str | None] = mapped_column(String(64), index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{SCHEMA}.conversations.id", ondelete="SET NULL"), index=True
    )
    # The caller's message that waits for its answer.
    pending_message_id: Mapped[uuid.UUID | None]
    # How the call ended, as a short code.
    outcome: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
