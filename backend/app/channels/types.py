"""Data types and errors of the channels module (re-exported by app.channels.interface)."""

import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

# phone: calls over sipgate Flow (decision 0038); the owner is a pseudonym per call, no account.
Channel = Literal["web", "slack", "phone"]
Role = Literal["user", "agent"]

# Holds the account of a person while its messages and cases are stored (see the privacy module).
# Raises AccountNotActiveError if the account is gone.
KeepAccount = Callable[[uuid.UUID], AbstractAsyncContextManager[None]]


class ChannelError(Exception):
    """Base class of the errors of the channels module."""


class AccountNotActiveError(ChannelError):
    """The account of the person was deleted or deactivated; nothing is stored for it."""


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
    # For the link to the knowledge page (decision 0048); None in older messages.
    external_id: str | None = None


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
    # The model that wrote this reply; None for messages of the person and fixed texts.
    model: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConversationSummary:
    """`busy`: the agent is still working on the last message; a new one has to wait.
    `waiting_approval`: an approval to a message of this conversation still waits for a person."""

    id: uuid.UUID
    channel: Channel
    title: str
    created_at: datetime
    updated_at: datetime
    busy: bool
    waiting_approval: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ConversationInfo(ConversationSummary):
    messages: tuple[MessageInfo, ...]
    # The model chosen for the next message (decision 0054); None: the task's model.
    model: str | None = None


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
