"""Sources of mails: the received mails of each mailbox of the agent, read through its pipeline
(decision 0060).

A mail never changes, so like the tickets there is no cursor: every run lists the mails page by
page, takes the new ones and drops those that left the mailbox. Only the text of a mail goes into
the index; attachments only with their names, because files of unknown origin are read only by the
sandbox runner (decision 0036). Mails are visible to all employees (the agent's company mailbox).
"""

import hashlib
import json
from collections.abc import Mapping
from typing import Final, cast

from app.connectors.interface import ConnectorError, Message, NotFoundError, SourceSystem
from app.knowledge.tickets import AvailableSystems, OpenReader
from app.knowledge.types import AccessTags, Changes, KnowledgeError, SourceDocument

# Source names are lower-case letters and underscores (check `source_format`).
MAIL_SOURCES: Final[Mapping[str, str]] = {"mock-mail": "mails", "gmail": "mails_gmail"}
MAIL_ACCESS: Final = AccessTags(
    public=False,
    roles=("employee", "accounting", "management"),
    areas=("support", "finance"),
)
_PAGE: Final = 100
_MAX_PAGES: Final = 1_000


def _version(message: Message) -> str:
    content = message.model_dump(mode="json", exclude={"synced_at", "attachments"})
    content["attachments"] = [attachment.name for attachment in message.attachments]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _text(message: Message) -> str:
    to = ", ".join(_one_line(item) for item in message.recipients)
    head = f"Mail {message.external_id} von {_one_line(message.sender)} an {to}"
    if message.cc:
        head += f", CC {', '.join(_one_line(item) for item in message.cc)}"
    head += f", empfangen am {message.created_at.date().isoformat()}."
    lines = [f"# {_one_line(message.subject) or '(ohne Betreff)'}", head, message.text]
    if message.attachments:
        names = ", ".join(_one_line(attachment.name) for attachment in message.attachments)
        lines.append(f"Anhänge (nur die Namen): {names}")
    return "\n\n".join(line for line in lines if line.strip())


class MailSource:
    """`available` names the systems that are set up now; a mailbox that is no longer set up
    has no mails, so they leave the index with the next run. An error of the pipeline stops the
    run and deletes nothing."""

    def __init__(
        self, open_reader: OpenReader, system: str, available: AvailableSystems | None = None
    ) -> None:
        self._open_reader = open_reader
        self._system = cast("SourceSystem", system)
        self._name = MAIL_SOURCES[system]
        self._available = available

    @property
    def name(self) -> str:
        return self._name

    async def _set_up(self) -> bool:
        if self._available is None:
            return True
        try:
            return self._system in await self._available()
        except Exception as exc:
            raise KnowledgeError("connections not available") from exc

    async def _all(self) -> dict[str, Message]:
        mails: dict[str, Message] = {}
        if not await self._set_up():
            return mails
        after: str | None = None
        try:
            async with self._open_reader() as reader:
                for _ in range(_MAX_PAGES):
                    page = await reader.list_messages(self._system, after, _PAGE)
                    mails.update((mail.external_id, mail) for mail in page)
                    if len(page) < _PAGE:
                        return mails
                    after = page[-1].external_id
        except ConnectorError as exc:
            raise KnowledgeError("mailbox not available") from exc
        raise KnowledgeError("too many mails")

    async def changes_since(self, cursor: str | None, known: Mapping[str, str]) -> Changes:
        current = await self._all()
        changed = tuple(
            sorted(name for name, mail in current.items() if known.get(name) != _version(mail))
        )
        return Changes(external_ids=changed, cursor=cursor)

    async def deletions_since(self, cursor: str | None, known: Mapping[str, str]) -> list[str]:
        del cursor  # no history: compare the mailbox with the index
        return sorted(set(known) - set(await self._all()))

    async def fetch(self, external_id: str) -> SourceDocument | None:
        try:
            async with self._open_reader() as reader:
                mail = await reader.get_message(self._system, external_id)
        except NotFoundError:
            return None
        except ConnectorError as exc:
            raise KnowledgeError("mailbox not available") from exc
        if mail.status != "received":
            return None
        return SourceDocument(
            external_id=mail.external_id,
            title=f"Mail {mail.external_id}: {_one_line(mail.subject)[:150]}",
            version=_version(mail),
            access=MAIL_ACCESS,
            text=_text(mail),
        )
