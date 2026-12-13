"""A mail from IMAP as the canonical message (pipelines/README.md, decision 0060).

List and get build the message the same way; only `get` carries the attachments' content. The
knowledge base compares both (version of a mail), so every other field must be equal.
"""

import base64
import datetime as dt
import hashlib
import re
from email import policy
from email.message import EmailMessage, MIMEPart
from email.parser import BytesParser
from email.utils import getaddresses
from html.parser import HTMLParser
from typing import Any, Final

# Files up to 5 MB carry their content, as in the canonical model; larger ones only name and size.
MAX_FILE_BYTES: Final = 5_000_000
# Text beyond this is cut; a mail is data for the agent, never a whole book.
MAX_TEXT_CHARS: Final = 200_000
_CUT: Final = "\n[gekürzt]"
_ADDRESS: Final = re.compile(r"^[^@\s,;<>]{1,64}@[^@\s,;<>]{1,189}$")
_MESSAGE_ID: Final = re.compile(r"<[^<>\s]{1,250}>")
_BULK: Final = re.compile(r"^(bulk|list|junk)$", re.IGNORECASE)
_BLOCKS: Final = frozenset(
    {"p", "div", "br", "li", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}
)
_HIDDEN: Final = frozenset({"script", "style", "head", "title"})


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag in _HIDDEN:
            self._hidden += 1
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN:
            self._hidden = max(0, self._hidden - 1)
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)


def _tidy(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.replace("\r\n", "\n").split("\n")]
    tidy = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return tidy if len(tidy) <= MAX_TEXT_CHARS else tidy[:MAX_TEXT_CHARS] + _CUT


def read(raw: bytes) -> EmailMessage:
    return BytesParser(policy=policy.default).parsebytes(raw)


def _content(part: MIMEPart) -> str:
    try:
        content = part.get_content()
    except LookupError, UnicodeError:
        # An unknown or wrong character set: replacement characters instead of no text.
        payload = part.get_payload(decode=True)
        content = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else ""
    return content if isinstance(content, str) else ""


def body_text(message: EmailMessage) -> str:
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = _content(part)
    if part.get_content_type() == "text/html":
        text = html_to_text(text)
    return _tidy(text)


def addresses(message: EmailMessage, name: str) -> list[str]:
    """Only the addresses, without display names."""
    values = [str(value) for value in message.get_all(name, [])]
    return [
        address.strip() for _, address in getaddresses(values) if _ADDRESS.match(address.strip())
    ]


def message_ids(value: object) -> list[str]:
    return _MESSAGE_ID.findall(str(value)) if value is not None else []


def thread_refs(message: EmailMessage) -> list[str]:
    """The earlier mails of the conversation, as a reply's References gets them (RFC 5322)."""
    references = message_ids(message.get("references"))
    if references:
        return references
    replied = message_ids(message.get("in-reply-to"))
    return replied[:1]


def own_id(message: EmailMessage) -> str | None:
    ids = message_ids(message.get("message-id"))
    return ids[0] if ids else None


def thread_id(refs: list[str], message_id: str | None) -> str | None:
    """The same for every mail of a conversation: a hash of its first Message-ID."""
    root = refs[0] if refs else message_id
    if root is None:
        return None
    return "t" + hashlib.sha256(root.lower().encode()).hexdigest()[:32]


def _attachments(message: EmailMessage, *, with_content: bool) -> list[dict[str, Any]]:
    files = []
    for part in message.iter_attachments():
        payload = part.get_payload(decode=True)
        data = payload if isinstance(payload, bytes) else b""
        fits = 0 < len(data) <= MAX_FILE_BYTES
        files.append(
            {
                "name": str(part.get_filename() or "Anhang"),
                "media_type": part.get_content_type(),
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest() if data else "",
                "content": base64.b64encode(data).decode() if with_content and fits else None,
            }
        )
    return files


def canonical(
    message: EmailMessage,
    *,
    external_id: str,
    created_at: dt.datetime,
    labels: list[str],
    with_content: bool,
    synced_at: str,
    note: str = "",
) -> dict[str, Any]:
    """A received mail. `note` replaces the text of a mail that was too large to read whole."""
    senders = addresses(message, "from")
    subject = " ".join(str(message.get("subject", "")).split())
    return {
        "source_system": "imap",
        "external_id": external_id,
        "synced_at": synced_at,
        "status": "received",
        "sender": senders[0] if senders else "",
        "recipients": addresses(message, "to"),
        "cc": addresses(message, "cc"),
        "subject": subject,
        "text": note or body_text(message),
        "created_at": created_at.astimezone(dt.UTC).isoformat(),
        "thread_id": thread_id(thread_refs(message), own_id(message)),
        "in_reply_to": None,
        "bulk": message.get("list-unsubscribe") is not None
        or bool(_BULK.match(str(message.get("precedence", "")).strip())),
        # The adapter does not know which server of the provider wrote which check result, so a
        # header of the mail proves nothing: a contact's level `own` never applies (0063).
        "authenticated": False,
        "labels": labels,
        "attachments": [] if note else _attachments(message, with_content=with_content),
    }
