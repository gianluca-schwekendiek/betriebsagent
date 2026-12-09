"""A mail to send or to file as a draft, in the conversation of the mail it answers."""

import datetime as dt
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from typing import Final

# References keeps the first mail and the latest ones (RFC 5322 allows shortening it).
_MAX_REFERENCES: Final = 20


@dataclass(frozen=True, slots=True, kw_only=True)
class Original:
    """The answered mail: its Message-ID and the earlier mails of its conversation."""

    message_id: str | None
    refs: tuple[str, ...]


def references(original: Original) -> list[str]:
    chain = [*original.refs, *([original.message_id] if original.message_id else [])]
    if len(chain) <= _MAX_REFERENCES:
        return chain
    return [chain[0], *chain[-(_MAX_REFERENCES - 1) :]]


def compose(
    *,
    sender: str,
    recipients: list[str],
    cc: list[str],
    subject: str,
    text: str,
    original: Original | None,
    now: dt.datetime,
) -> EmailMessage:
    """Addresses and subject are checked before (no line breaks), so no header can be added."""
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject
    message["Date"] = format_datetime(now)
    message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2])
    if original is not None and original.message_id is not None:
        message["In-Reply-To"] = original.message_id
        message["References"] = " ".join(references(original))
    message.set_content(text)
    return message
