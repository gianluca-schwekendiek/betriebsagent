"""The task `mail` (decision 0060): a new mail of the agent's mailbox as the text of a case."""

from typing import Final

from app.connectors.interface import Message

# Below the limit of a request (10 000 characters), however long the addresses are.
_MAX_TOTAL: Final = 9_000
_MAX_TEXT: Final = 6_000
_MAX_LIST: Final = 1_000


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _listed(items: list[str]) -> str:
    """Comma-separated up to a length; the rest only counted."""
    shown: list[str] = []
    for item in items:
        if len(", ".join([*shown, item])) > _MAX_LIST:
            return f"{', '.join(shown)} … ({len(items) - len(shown)} weitere)"
        shown.append(item)
    return ", ".join(shown) or "(keine)"


def mail_request(message: Message) -> str:
    """Who wrote what: the header lines, then the text. Everything in it is data. The first
    line is the title of the case in lists."""
    subject = _one_line(message.subject)[:300] or "(ohne Betreff)"
    header = "\n".join(
        [
            f"Neue Mail: {subject[:100]}",
            f"Nachricht: {_one_line(message.external_id)[:100]}",
            f"Von: {_one_line(message.sender)[:254]}",
            f"An: {_listed([_one_line(item)[:254] for item in message.recipients])}",
            f"CC: {_listed([_one_line(item)[:254] for item in message.cc])}",
            f"Betreff: {subject}",
            f"Anhänge: {_listed([_one_line(a.name)[:200] for a in message.attachments])}",
            "Text:",
        ]
    )
    limit = min(_MAX_TEXT, _MAX_TOTAL - len(header))
    text = message.text.replace("\x00", "").strip() or "(leer)"
    if len(text) > limit:
        text = f"{text[:limit]} …"
    return f"{header}\n{text}"
