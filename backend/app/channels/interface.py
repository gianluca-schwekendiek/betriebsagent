"""Public interface of the channels module: conversations in the chat channels.

Other modules import from this module only via this file. A message starts a triage case; the
agent's replies follow the state of the case. Only the person of a conversation sees its content.
"""

from app.channels.links import CODE_MINUTES, LinkCode, SlackLinkInfo, SlackLinks
from app.channels.render import AI_NOTICE
from app.channels.service import (
    ConversationRecords,
    ConversationRuntime,
    ConversationService,
)
from app.channels.slack import SlackRuntime
from app.channels.types import (
    AccountNotActiveError,
    Channel,
    ChannelError,
    ConversationBusyError,
    ConversationInfo,
    ConversationNotFoundError,
    ConversationSummary,
    InvalidMessageError,
    KeepAccount,
    MessageConflictError,
    MessageInfo,
    MessageSource,
    Outgoing,
)

__all__ = [
    "AI_NOTICE",
    "CODE_MINUTES",
    "AccountNotActiveError",
    "Channel",
    "ChannelError",
    "ConversationBusyError",
    "ConversationInfo",
    "ConversationNotFoundError",
    "ConversationRecords",
    "ConversationRuntime",
    "ConversationService",
    "ConversationSummary",
    "InvalidMessageError",
    "KeepAccount",
    "LinkCode",
    "MessageConflictError",
    "MessageInfo",
    "MessageSource",
    "Outgoing",
    "SlackLinkInfo",
    "SlackLinks",
    "SlackRuntime",
]
