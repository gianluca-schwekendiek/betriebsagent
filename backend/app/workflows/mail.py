"""New mails of the agent's mailbox (decision 0060): which of them get an answer proposed."""

import re
from typing import Final

from app.agent.interface import AgentTask
from app.connectors.interface import Message

MAIL_TASK: Final[AgentTask] = "mail"
# Mails of the agent are decided like the rule of send_mail says: in support, by management.
MAIL_AREA: Final = "support"
_NO_REPLY: Final = re.compile(
    r"^(?:no-?reply|do-?not-?reply|mailer-daemon|postmaster)(?:[+._-].*)?$", re.IGNORECASE
)


def reply_skip(message: Message) -> str | None:
    """Why a new mail gets no answer proposed, as a short code; None if it gets one."""
    if message.status != "received":
        return "not_received"
    if message.bulk:
        return "bulk"
    sender = message.sender.strip().lower()
    if _NO_REPLY.match(sender.partition("@")[0]):
        return "no_reply"
    if sender in {item.strip().lower() for item in message.recipients}:
        return "own"
    return None
