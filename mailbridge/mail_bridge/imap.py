"""IMAP with the standard library: sign in, folders, search, read without flags, append.

Folders are only examined (read-only), and bodies are fetched with BODY.PEEK: reading never
marks a mail as read in the mailbox. Errors become BridgeError without the server's text.
"""

import contextlib
import datetime as dt
import imaplib
import re
import ssl
import time
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Final, Self

from mail_bridge import utf7
from mail_bridge.errors import AUTH, INVALID, NOT_FOUND, UPSTREAM, BridgeError
from mail_bridge.providers import Provider

TIMEOUT_SECONDS: Final = 20.0
INBOX: Final = "INBOX"
# UIDs per FETCH command, so no command line grows too long.
_BATCH: Final = 200
_MONTHS: Final = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
_INTERNALDATE: Final = re.compile(
    rb'INTERNALDATE "\s?(\d{1,2})-([A-Za-z]{3})-(\d{4}) '
    rb'(\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})"'
)
_UID: Final = re.compile(rb"\bUID (\d+)")
_SIZE: Final = re.compile(rb"\bRFC822\.SIZE (\d+)")
_RECORD_START: Final = re.compile(rb"^\d+ \(")
_LIST: Final = re.compile(r'^\((?P<flags>[^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (?P<name>.+)$')


@dataclass(frozen=True, slots=True, kw_only=True)
class Meta:
    uid: int
    arrived: dt.datetime
    size: int
    header: bytes


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderInfo:
    name: str
    # As the server spells it: modified UTF-7, for commands.
    raw: str
    flags: frozenset[str]


def internaldate(meta: bytes) -> dt.datetime | None:
    match = _INTERNALDATE.search(meta)
    if match is None:
        return None
    day, month, year, hour, minute, second, sign, off_h, off_m = (
        part.decode() for part in match.groups()
    )
    if month.title() not in _MONTHS:
        return None
    offset = dt.timedelta(hours=int(off_h), minutes=int(off_m)) * (1 if sign == "+" else -1)
    return dt.datetime(
        int(year),
        _MONTHS.index(month.title()) + 1,
        int(day),
        int(hour),
        int(minute),
        int(second),
        tzinfo=dt.timezone(offset),
    )


def search_date(moment: dt.datetime) -> str:
    """IMAP's date for SEARCH SINCE, one day earlier: the server compares dates in its own time
    zone, and the adapter filters by the exact arrival afterwards."""
    day = (moment.astimezone(dt.UTC) - dt.timedelta(days=1)).date()
    return f"{day.day:02d}-{_MONTHS[day.month - 1]}-{day.year}"


def records(data: list[Any]) -> list[tuple[bytes, bytes | None]]:
    """The FETCH answers: the data items and the literal of each. A server may send items after
    the literal; those belong to the same answer."""
    found: list[list[Any]] = []
    for item in data:
        if isinstance(item, tuple) and len(item) == 2:  # noqa: PLR2004 (prefix and literal)
            found.append([bytes(item[0]), bytes(item[1])])
        elif isinstance(item, bytes):
            if _RECORD_START.match(item) or not found:
                found.append([item, None])
            else:
                found[-1][0] += item
    return [(meta, literal) for meta, literal in found]


def quote(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _unquote(text: str) -> str:
    if len(text) >= 2 and text[0] == text[-1] == '"':  # noqa: PLR2004
        return re.sub(r"\\(.)", r"\1", text[1:-1])
    return text


def folder_list(data: list[Any]) -> list[FolderInfo]:
    folders = []
    for item in data:
        if isinstance(item, tuple):
            line, raw = bytes(item[0]).decode(errors="replace"), bytes(item[1]).decode()
            match = _LIST.match(line.rsplit(" ", 1)[0] + " x")
        elif isinstance(item, bytes):
            line = item.decode(errors="replace")
            match = _LIST.match(line)
            raw = _unquote(match["name"]) if match else ""
        else:
            continue
        if match is None or not raw:
            continue
        try:
            name = utf7.decode(raw)
        except ValueError:
            name = raw
        flags = frozenset(flag.lower() for flag in match["flags"].split())
        folders.append(FolderInfo(name=name, raw=raw, flags=flags))
    return folders


def find_folder(folders: list[FolderInfo], name: str) -> FolderInfo | None:
    """A folder by name, also below INBOX (`INBOX/Rechnungen`, `INBOX.Rechnungen`)."""
    wanted = {name.casefold(), f"inbox/{name}".casefold(), f"inbox.{name}".casefold()}
    for folder in folders:
        if folder.name == name:
            return folder
    for folder in folders:
        if folder.name.casefold() in wanted:
            return folder
    return None


def special_folder(
    folders: list[FolderInfo], flag: str, fallback: tuple[str, ...]
) -> FolderInfo | None:
    """The folder with the special use (RFC 6154), else the first known name."""
    for folder in folders:
        if flag.lower() in folder.flags:
            return folder
    for name in fallback:
        found = find_folder(folders, name)
        if found is not None:
            return found
    return None


class Mailbox:
    """One IMAP session per request. Use as a context manager."""

    def __init__(self, provider: Provider, user: str, password: str) -> None:
        self._provider = provider
        self._user = user
        self._password = password
        self._conn: imaplib.IMAP4 | None = None

    def __enter__(self) -> Self:
        provider = self._provider
        try:
            if provider.tls:
                conn: imaplib.IMAP4 = imaplib.IMAP4_SSL(
                    provider.imap_host,
                    provider.imap_port,
                    ssl_context=ssl.create_default_context(),
                    timeout=TIMEOUT_SECONDS,
                )
            else:
                conn = imaplib.IMAP4(
                    provider.imap_host, provider.imap_port, timeout=TIMEOUT_SECONDS
                )
        except OSError, imaplib.IMAP4.error:
            raise BridgeError(UPSTREAM, "imap_unreachable") from None
        self._conn = conn
        try:
            if "AUTH=PLAIN" in conn.capabilities:
                # PLAIN sends the password as UTF-8; LOGIN only knows ASCII.
                secret = f"\0{self._user}\0{self._password}".encode()
                conn.authenticate("PLAIN", lambda _challenge: secret)
            else:
                conn.login(self._user, self._password)
        except imaplib.IMAP4.error, UnicodeError:
            self._close()
            raise BridgeError(AUTH, "auth_failed") from None
        except OSError:
            self._close()
            raise BridgeError(UPSTREAM, "imap_unreachable") from None
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._close()

    def _close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is None:
            return
        with contextlib.suppress(OSError, imaplib.IMAP4.error):
            conn.logout()

    @property
    def _imap(self) -> imaplib.IMAP4:
        if self._conn is None:
            raise BridgeError(UPSTREAM, "imap_closed")
        return self._conn

    def _call(self, name: str, *args: Any) -> list[Any]:
        try:
            typ, data = getattr(self._imap, name)(*args)
        except OSError, imaplib.IMAP4.error:
            raise BridgeError(UPSTREAM, "imap_failed") from None
        if typ != "OK":
            raise BridgeError(UPSTREAM, "imap_failed")
        return list(data)

    def folders(self) -> list[FolderInfo]:
        return folder_list(self._call("list"))

    def examine(self, folder: str) -> int | None:
        """Opens a folder read-only; its UIDVALIDITY, or None if the folder is missing."""
        try:
            typ, _ = self._imap.select(quote(folder), readonly=True)
        except OSError, imaplib.IMAP4.abort:
            raise BridgeError(UPSTREAM, "imap_failed") from None
        except imaplib.IMAP4.error:
            return None
        if typ != "OK":
            return None
        _, data = self._imap.response("UIDVALIDITY")
        try:
            return int(data[0])
        except IndexError, TypeError, ValueError:
            raise BridgeError(UPSTREAM, "no_uidvalidity") from None

    def search_since(self, moment: dt.datetime) -> list[int]:
        data = self._call("uid", "SEARCH", "SINCE", search_date(moment))
        found = data[0] if data and isinstance(data[0], bytes) else b""
        return [int(uid) for uid in found.split()]

    def _fetch(self, uids: list[int], items: str) -> list[tuple[bytes, bytes | None]]:
        found: list[tuple[bytes, bytes | None]] = []
        for start in range(0, len(uids), _BATCH):
            batch = ",".join(str(uid) for uid in uids[start : start + _BATCH])
            found += records(self._call("uid", "FETCH", batch, items))
        return found

    def metas(self, uids: list[int]) -> list[Meta]:
        """Arrival, size and Message-ID of the mails, without their bodies."""
        found = []
        for meta, literal in self._fetch(
            uids, "(UID INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])"
        ):
            uid, size, arrived = _UID.search(meta), _SIZE.search(meta), internaldate(meta)
            if uid is None or size is None or arrived is None:
                continue
            found.append(
                Meta(uid=int(uid[1]), arrived=arrived, size=int(size[1]), header=literal or b"")
            )
        return found

    def bodies(self, uids: list[int], *, header_only: bool = False) -> dict[int, bytes]:
        part = "BODY.PEEK[HEADER]" if header_only else "BODY.PEEK[]"
        found = {}
        for meta, literal in self._fetch(uids, f"(UID {part})"):
            uid = _UID.search(meta)
            if uid is not None and literal is not None:
                found[int(uid[1])] = literal
        return found

    def headers(self, uid: int) -> bytes | None:
        items = "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES)])"
        for meta, literal in self._fetch([uid], items):
            found = _UID.search(meta)
            if found is not None and int(found[1]) == uid:
                return literal
        return None

    def append(self, folder: str, flags: str, message: bytes) -> None:
        self._call("append", quote(folder), flags, imaplib.Time2Internaldate(time.time()), message)


def check_folder_name(name: str) -> str:
    """A folder name from the request: printable, short, no wildcard."""
    if not 0 < len(name) <= 100 or any(ord(c) < 32 or c in "*%" for c in name):  # noqa: PLR2004
        raise BridgeError(INVALID, "invalid_folder")
    return name


def not_found() -> BridgeError:
    return BridgeError(NOT_FOUND, "not_found")
