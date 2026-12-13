"""Sources of mails: the received mails of each mailbox of the agent, read through its pipeline
(decision 0060).

A mail never changes, so like the tickets there is no cursor: every run lists the mails page by
page, takes the new ones and drops those that left the mailbox. Only the text of a mail goes into
the index; attachments only with their names, because files of unknown origin are read only by the
sandbox runner (decision 0036). Mails are visible to all employees (the agent's company mailbox).
"""

import hashlib
import hmac
import json
import re
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Final, cast

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.connectors.interface import ConnectorError, Message, NotFoundError, SourceSystem
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.models import Chunk, Document, MailExclusion
from app.knowledge.tickets import AvailableSystems, OpenReader
from app.knowledge.types import AccessTags, Changes, KnowledgeError, SourceDocument

# Source names are lower-case letters and underscores (check `source_format`).
MAIL_SOURCES: Final[Mapping[str, str]] = {
    "mock-mail": "mails",
    "gmail": "mails_gmail",
    "imap": "mails_imap",
}
MAIL_ACCESS: Final = AccessTags(
    public=False,
    roles=("employee", "accounting", "management"),
    areas=("support", "finance"),
)
_PAGE: Final = 100
_MAX_PAGES: Final = 1_000
# The pseudonym key of decision 0038 (caller numbers), also for the senders of erased mails.
PSEUDONYM_KEY: Final = "phone_number_hmac_key"

Pseudonym = Callable[[str], str]
Excluded = Callable[[], Awaitable[Collection[str]]]


def sender_hmac(key: bytes, address: str) -> str:
    """The same address in any case of letters gives the same value; the value never gives the
    address."""
    return hmac.new(key, address.strip().lower().encode(), hashlib.sha256).hexdigest()


def mail_sender_hmac(settings: Settings, address: str) -> str:
    return sender_hmac(settings.read_secret(PSEUDONYM_KEY).get_secret_value().encode(), address)


async def exclude_mail_sender(db: Database, hashed: str) -> None:
    """The mails of this sender leave the index with the next run of each mail source."""
    async with db.transaction() as s:
        await s.execute(insert(MailExclusion).values(sender_hmac=hashed).on_conflict_do_nothing())


async def stored_mails_from(db: Database, address: str) -> list[dict[str, str]]:
    """The mails of this sender as the index holds them, for an export: found by the line
    `Mail <number> von <address> an` that every mail document starts with (see `_text`)."""
    marker = f" von {address.strip().lower()} an "
    async with db.transaction() as s:
        documents = (
            await s.scalars(
                select(Document)
                .where(
                    Document.source.in_(MAIL_SOURCES.values()),
                    Document.id.in_(
                        select(Chunk.document_id).where(
                            func.lower(Chunk.content).contains(marker, autoescape=True)
                        )
                    ),
                )
                .order_by(Document.source, Document.external_id)
            )
        ).all()
        mails: list[dict[str, str]] = []
        for document in documents:
            chunks = await s.scalars(
                select(Chunk.content)
                .where(Chunk.document_id == document.id)
                .order_by(Chunk.position)
            )
            mails.append(
                {
                    "source": document.source,
                    "external_id": document.external_id,
                    "title": document.title,
                    "text": "\n\n".join(chunks),
                }
            )
        return mails


async def excluded_mail_senders(db: Database) -> frozenset[str]:
    async with db.transaction() as s:
        return frozenset(await s.scalars(select(MailExclusion.sender_hmac)))


def _version(message: Message) -> str:
    content = message.model_dump(mode="json", exclude={"synced_at", "attachments"})
    content["attachments"] = [attachment.name for attachment in message.attachments]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


_HEADER: Final = re.compile(
    r"^Mail (?P<number>\S+) von (?P<sender>\S+) an (?P<to>.*?)(?:, CC (?P<cc>.*?))?,"
    r" empfangen am (?P<date>\d{4}-\d{2}-\d{2}), Verlauf (?P<thread>\S+)\.$"
)


@dataclass(frozen=True, slots=True, kw_only=True)
class MailHeader:
    number: str
    sender: str
    recipients: tuple[str, ...]
    cc: tuple[str, ...]
    received: str
    thread: str


def parse_header(line: str) -> MailHeader | None:
    """The header line `_text` writes; None for anything else."""
    match = _HEADER.match(line.strip())
    if match is None:
        return None

    def split(value: str | None) -> tuple[str, ...]:
        return tuple(item for item in (value or "").split(", ") if item)

    return MailHeader(
        number=match["number"],
        sender=match["sender"],
        recipients=split(match["to"]),
        cc=split(match["cc"]),
        received=match["date"],
        thread=match["thread"],
    )


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _text(message: Message) -> str:
    to = ", ".join(_one_line(item) for item in message.recipients)
    head = f"Mail {message.external_id} von {_one_line(message.sender)} an {to}"
    if message.cc:
        head += f", CC {', '.join(_one_line(item) for item in message.cc)}"
    head += f", empfangen am {message.created_at.date().isoformat()}"
    # The conversation, for the page Mail (decision 0060); a header line `parse_header` reads.
    head += f", Verlauf {message.thread_id or message.external_id}."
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
        self,
        open_reader: OpenReader,
        system: str,
        available: AvailableSystems | None = None,
        *,
        excluded: Excluded | None = None,
        pseudonym: Pseudonym | None = None,
    ) -> None:
        """`excluded` and `pseudonym`: the HMACs of erased senders and how an address becomes
        one; their mails are left out (decision 0060)."""
        self._open_reader = open_reader
        self._system = cast("SourceSystem", system)
        self._name = MAIL_SOURCES[system]
        self._available = available
        self._excluded = excluded
        self._pseudonym = pseudonym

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

    async def _left_out(self) -> Callable[[Message], bool]:
        if self._excluded is None or self._pseudonym is None:
            return lambda _mail: False
        excluded, pseudonym = set(await self._excluded()), self._pseudonym
        return lambda mail: pseudonym(mail.sender) in excluded

    async def _all(self) -> dict[str, Message]:
        left_out = await self._left_out()
        return {name: mail for name, mail in (await self._listed()).items() if not left_out(mail)}

    async def _listed(self) -> dict[str, Message]:
        mails: dict[str, Message] = {}
        if not await self._set_up():
            return mails
        after: str | None = None
        try:
            async with self._open_reader() as reader:
                for _ in range(_MAX_PAGES):
                    page = await reader.list_messages(self._system, after, _PAGE)
                    # A page may be shorter than asked for (large mails): only an empty one ends.
                    if not page:
                        return mails
                    mails.update((mail.external_id, mail) for mail in page)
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
        if mail.status != "received" or (await self._left_out())(mail):
            return None
        return SourceDocument(
            external_id=mail.external_id,
            title=f"Mail {mail.external_id}: {_one_line(mail.subject)[:150]}",
            version=_version(mail),
            access=MAIL_ACCESS,
            text=_text(mail),
        )
