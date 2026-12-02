"""Data types and errors of the channels module (re-exported by app.channels.interface)."""

import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Channel = Literal["web", "slack"]
Role = Literal["user", "agent"]

# Holds the account of a person while a case is created for it (see PrivacyService.keep_account).
KeepAccount = Callable[[uuid.UUID], AbstractAsyncContextManager[None]]


class ChannelError(Exception):
    """Base class of the errors of the channels module."""


class ConversationNotFoundError(ChannelError):
    """The conversation does not exist or belongs to another person."""


class ConversationBusyError(ChannelError):
    """The agent is still working on the last message of this conversation."""


class MessageConflictError(ChannelError):
    """The same request ID was already used for another text or conversation."""


class InvalidMessageError(ChannelError):
    """The text is empty, too long or contains characters that cannot be stored."""


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageSource:
    """A knowledge source an answer cites, as the person may see it."""

    label: str
    title: str
    heading: str
    source: str


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageInfo:
    id: uuid.UUID
    role: Role
    kind: str
    text: str
    sources: tuple[MessageSource, ...]
    case_id: uuid.UUID | None
    approval_id: uuid.UUID | None
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class ConversationSummary:
    id: uuid.UUID
    channel: Channel
    title: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class ConversationInfo(ConversationSummary):
    """`busy`: the agent is still working on the last message; a new one has to wait."""

    busy: bool
    messages: tuple[MessageInfo, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Outgoing:
    """A reply of the agent that still has to be sent to the channel of its conversation."""

    message_id: uuid.UUID
    conversation_id: uuid.UUID
    owner_id: uuid.UUID
    external_ref: str
    kind: str
    text: str
    sources: tuple[MessageSource, ...]
    approval_id: uuid.UUID | None
