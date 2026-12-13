"""The operations of the pipelines: list, get, send and file a draft (pipelines/imap/README.md).

`list` reads INBOX and the folder of invoices from the later of read position and connection,
oldest first; the folder becomes the mail's label. A page is never short while mails remain:
the knowledge base stops at a short page and would take the rest for deleted.
"""

import contextlib
import datetime as dt
import hashlib
import logging
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Final, Protocol

from mail_bridge import parse
from mail_bridge.compose import Original, compose, references
from mail_bridge.errors import AUTH, INVALID, UPSTREAM, BridgeError
from mail_bridge.ids import Folder, MailId, parse_id
from mail_bridge.imap import (
    INBOX,
    TIMEOUT_SECONDS,
    FolderInfo,
    Meta,
    find_folder,
    not_found,
    special_folder,
)
from mail_bridge.providers import Provider

# Larger mails are read only up to their header; the text says so (docs/IMAP.md).
MAX_MAIL_BYTES: Final = 25_000_000
TOO_LARGE: Final = (
    "[Diese Mail ist größer als 25 MB. Der Mail-Adapter hat nur Absender, Empfänger und Betreff "
    "gelesen; Text und Anhänge stehen nur im Postfach.]"
)
# Raw mails held at once while a page is read, and raw mails of a whole page: n8n waits 30 seconds
# for a page. Always at least one mail, so every page gets on.
_BATCH_BYTES: Final = 5_000_000
_PAGE_BYTES: Final = 30_000_000
_log = logging.getLogger("mail_bridge")


class Store(Protocol):
    """What the operations need from an IMAP session (imap.Mailbox; a fake in the tests)."""

    def folders(self) -> list[FolderInfo]: ...

    def examine(self, folder: str) -> int | None: ...

    def search_since(self, moment: dt.datetime) -> list[int]: ...

    def metas(self, uids: list[int]) -> list[Meta]: ...

    def bodies(self, uids: list[int], *, header_only: bool = False) -> dict[int, bytes]: ...

    def headers(self, uid: int) -> bytes | None: ...

    def append(self, folder: str, flags: str, message: bytes) -> None: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class _Candidate:
    mail_id: MailId
    raw_folder: str
    label: str | None
    meta: Meta


def _ms(moment: dt.datetime) -> int:
    return int(moment.timestamp() * 1000)


def _synced() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def _sources(store: Store, invoice_folder: str) -> list[tuple[Folder, str, str | None]]:
    """INBOX, and the folder of invoices if it exists: (letter, name for commands, label)."""
    sources: list[tuple[Folder, str, str | None]] = [("i", INBOX, None)]
    found = find_folder(store.folders(), invoice_folder)
    if found is not None:
        sources.append(("r", found.raw, invoice_folder))
    return sources


def _message(candidate: _Candidate, raw: bytes, *, with_content: bool) -> dict[str, Any]:
    large = candidate.meta.size > MAX_MAIL_BYTES
    return parse.canonical(
        parse.read(raw),
        external_id=str(candidate.mail_id),
        created_at=candidate.meta.arrived,
        labels=[candidate.label] if candidate.label else [],
        with_content=with_content,
        synced_at=_synced(),
        note=TOO_LARGE if large else "",
    )


def _read(
    store: Store, candidates: list[_Candidate], *, with_content: bool
) -> list[dict[str, Any]]:
    """The candidates' mails in their order; one that vanished meanwhile is left out."""
    messages: dict[MailId, dict[str, Any]] = {}
    for folder in {c.raw_folder for c in candidates}:
        in_folder = [c for c in candidates if c.raw_folder == folder]
        if store.examine(folder) is None:
            continue
        for header_only in (False, True):
            chosen = [c for c in in_folder if (c.meta.size > MAX_MAIL_BYTES) == header_only]
            while chosen:
                batch = _within(chosen, _BATCH_BYTES)
                chosen = chosen[len(batch) :]
                found = store.bodies([c.mail_id.uid for c in batch], header_only=header_only)
                for c in batch:
                    raw = found.pop(c.mail_id.uid, None)
                    if raw is not None:
                        messages[c.mail_id] = _message(c, raw, with_content=with_content)
    return [messages[c.mail_id] for c in candidates if c.mail_id in messages]


def _read_bytes(candidate: _Candidate) -> int:
    """What is read of a mail: of one that is too large only its header."""
    return 0 if candidate.meta.size > MAX_MAIL_BYTES else candidate.meta.size


def _within(candidates: list[_Candidate], limit: int) -> list[_Candidate]:
    """The first candidates up to the limit, at least one."""
    total = 0
    for n, candidate in enumerate(candidates):
        total += _read_bytes(candidate)
        if n and total > limit:
            return candidates[:n]
    return candidates


def _without_copies(candidates: list[_Candidate]) -> list[_Candidate]:
    """A mail in INBOX and in the folder of invoices counts once, as the invoice."""
    invoices = {
        parse.own_id(parse.read(c.meta.header))
        for c in candidates
        if c.mail_id.folder == "r" and c.meta.header
    } - {None}
    return [
        c
        for c in candidates
        if c.mail_id.folder == "r"
        or not c.meta.header
        or parse.own_id(parse.read(c.meta.header)) not in invoices
    ]


def list_messages(
    store: Store, *, after: MailId | None, limit: int, since: dt.datetime, invoice_folder: str
) -> list[dict[str, Any]]:
    start = max(since, dt.datetime.fromtimestamp(after.ms / 1000, dt.UTC)) if after else since
    candidates: list[_Candidate] = []
    for letter, raw_folder, label in _sources(store, invoice_folder):
        uidvalidity = store.examine(raw_folder)
        if uidvalidity is None:
            continue
        for meta in store.metas(store.search_since(start)):
            mail_id = MailId(_ms(meta.arrived), letter, uidvalidity, meta.uid)
            if meta.arrived < since or (after is not None and mail_id <= after):
                continue
            candidates.append(
                _Candidate(mail_id=mail_id, raw_folder=raw_folder, label=label, meta=meta)
            )
    pending = sorted(_without_copies(candidates), key=lambda c: c.mail_id)
    page: list[dict[str, Any]] = []
    budget = _PAGE_BYTES
    while pending and len(page) < limit and (budget > 0 or not page):
        batch = _within(pending[: limit - len(page)], budget)
        pending = pending[len(batch) :]
        budget -= sum(map(_read_bytes, batch))
        page += _read(store, batch, with_content=False)
    return page


def _meta(store: Store, mail_id: MailId, invoice_folder: str) -> tuple[str, str | None, Meta]:
    """Folder, label and data of a mail whose ID fits in every part, arrival included: an ID
    made up from a known UID finds nothing. Raises not found."""
    raw_folder, label = _folder_of(store, mail_id.folder, invoice_folder)
    if store.examine(raw_folder) != mail_id.uidvalidity:
        raise not_found()
    metas = [m for m in store.metas([mail_id.uid]) if m.uid == mail_id.uid]
    if not metas or _ms(metas[0].arrived) != mail_id.ms:
        raise not_found()
    return raw_folder, label, metas[0]


def get_message(store: Store, mail_id: MailId, invoice_folder: str) -> dict[str, Any]:
    raw_folder, label, meta = _meta(store, mail_id, invoice_folder)
    candidate = _Candidate(mail_id=mail_id, raw_folder=raw_folder, label=label, meta=meta)
    found = _read(store, [candidate], with_content=True)
    if not found:
        raise not_found()
    return found[0]


def _folder_of(store: Store, letter: Folder, invoice_folder: str) -> tuple[str, str | None]:
    if letter == "i":
        return INBOX, None
    found = find_folder(store.folders(), invoice_folder)
    if found is None:
        raise not_found()
    return found.raw, invoice_folder


def original(store: Store, reply_to: str, invoice_folder: str) -> Original:
    """Message-ID and conversation of the answered mail. Raises not found."""
    mail_id = parse_id(reply_to)
    if mail_id is None:
        raise not_found()
    _meta(store, mail_id, invoice_folder)
    header = store.headers(mail_id.uid)
    if header is None:
        raise not_found()
    message = parse.read(header)
    return Original(message_id=parse.own_id(message), refs=tuple(parse.thread_refs(message)))


@dataclass(frozen=True, slots=True, kw_only=True)
class Draft:
    recipients: list[str]
    cc: list[str]
    subject: str
    text: str
    in_reply_to: str | None


Smtp = Callable[[Provider, str, str, EmailMessage | None, list[str]], None]


def smtp(
    provider: Provider, user: str, password: str, message: EmailMessage | None, to: list[str]
) -> None:
    """Sends the message; without a message only signs in (the connection test)."""
    try:
        if provider.tls:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                provider.smtp_host,
                provider.smtp_port,
                context=ssl.create_default_context(),
                timeout=TIMEOUT_SECONDS,
            )
        else:
            client = smtplib.SMTP(provider.smtp_host, provider.smtp_port, timeout=TIMEOUT_SECONDS)
    except OSError:
        raise BridgeError(UPSTREAM, "smtp_unreachable") from None
    try:
        try:
            client.login(user, password)
        except smtplib.SMTPAuthenticationError, smtplib.SMTPNotSupportedError, UnicodeError:
            raise BridgeError(AUTH, "auth_failed") from None
        if message is None:
            return
        try:
            refused = client.send_message(message, from_addr=user, to_addrs=to)
        except smtplib.SMTPRecipientsRefused:
            # No recipient was accepted: nothing went out.
            raise BridgeError(INVALID, "recipients_refused") from None
        if refused:
            # Some recipients got it, some did not: the outcome is not a clean yes or no.
            raise BridgeError(UPSTREAM, "partly_refused")
    except smtplib.SMTPException, OSError:
        raise BridgeError(UPSTREAM, "smtp_failed") from None
    finally:
        with contextlib.suppress(smtplib.SMTPException, OSError):
            client.quit()


def check(
    store: Store,
    *,
    provider: Provider,
    user: str,
    password: str,
    invoice_folder: str,
    send: Smtp = smtp,
) -> None:
    """The connection test (TEST_ID): signed in at IMAP already, now at SMTP. A missing folder
    of invoices is no error: until it exists, no mail is an invoice (docs/IMAP.md)."""
    if store.examine(INBOX) is None:
        raise BridgeError(UPSTREAM, "no_inbox")
    if find_folder(store.folders(), invoice_folder) is None:
        _log.warning("connection test: no folder for invoices yet")
    send(provider, user, password, None, [])


def write(
    store: Store,
    provider: Provider,
    user: str,
    password: str,
    draft: Draft,
    *,
    invoice_folder: str,
    as_draft: bool,
    send: Smtp = smtp,
) -> dict[str, Any]:
    """Sends the mail (or files it as a draft) and returns it as a canonical message."""
    answered = original(store, draft.in_reply_to, invoice_folder) if draft.in_reply_to else None
    now = dt.datetime.now(dt.UTC)
    message = compose(
        sender=user,
        recipients=draft.recipients,
        cc=draft.cc,
        subject=draft.subject,
        text=draft.text,
        original=answered,
        now=now,
    )
    folders = store.folders()
    if as_draft:
        drafts = special_folder(folders, "\\Drafts", provider.drafts)
        if drafts is None:
            raise BridgeError(UPSTREAM, "no_drafts_folder")
        store.append(drafts.raw, "(\\Draft \\Seen)", message.as_bytes())
    else:
        send(provider, user, password, message, [*draft.recipients, *draft.cc])
        sent = special_folder(folders, "\\Sent", provider.sent)
        try:
            if sent is None:
                raise BridgeError(UPSTREAM, "no_sent_folder")
            store.append(sent.raw, "(\\Seen)", message.as_bytes())
        except BridgeError as exc:
            # The mail is out; only the copy is missing.
            _log.warning("sent, but no copy in the sent folder code=%s", exc.code)
    message_id = str(message["Message-ID"])
    refs = references(answered) if answered is not None else []
    return {
        "source_system": "imap",
        "external_id": "m" + hashlib.sha256(message_id.encode()).hexdigest()[:40],
        "synced_at": now.isoformat(),
        "status": "draft" if as_draft else "sent",
        "sender": user,
        "recipients": draft.recipients,
        "cc": draft.cc,
        "subject": draft.subject,
        "text": draft.text,
        "created_at": now.isoformat(),
        "thread_id": parse.thread_id(refs, message_id),
        "in_reply_to": draft.in_reply_to,
        "bulk": False,
        "authenticated": False,
        "labels": [],
        "attachments": [],
    }
