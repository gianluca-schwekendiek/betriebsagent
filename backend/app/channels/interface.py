"""Public interface of the channels module: conversations in the chat channels.

Other modules import from this module only via this file. A message starts a triage case; the
agent's replies follow the state of the case. Only the person of a conversation sees its content.
Calls over sipgate Flow are conversations too, owned by a pseudonym of the call (decision 0038).
"""

from app.channels.links import CODE_MINUTES, LinkCode, SlackLinkInfo, SlackLinks
from app.channels.phone import (
    HMAC_KEY,
    InvalidPhoneEventError,
    PhoneCalls,
    caller_hmac,
    phone_conversations,
    token_matches,
    webhook_token,
)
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
    "HMAC_KEY",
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
    "InvalidPhoneEventError",
    "KeepAccount",
    "LinkCode",
    "MessageConflictError",
    "MessageInfo",
    "MessageSource",
    "Outgoing",
    "PhoneCalls",
    "SlackLinkInfo",
    "SlackLinks",
    "SlackRuntime",
    "caller_hmac",
    "phone_conversations",
    "token_matches",
    "webhook_token",
]
