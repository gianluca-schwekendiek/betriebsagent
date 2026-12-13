"""The mail adapter mail-bridge without a mail server (decision 0061): IDs, folder names, parsing,
composing and the operations on a fake IMAP session. GreenMail checks the protocol in the e2e
test (test_imap_e2e.py)."""

import base64
import datetime as dt
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from typing import Any

import httpx2
import pytest

from mail_bridge import main, parse, service, utf7
from mail_bridge.compose import Original, compose, references
from mail_bridge.errors import BridgeError
from mail_bridge.ids import TEST_ID, MailId, parse_id
from mail_bridge.imap import (
    FolderInfo,
    Mailbox,
    Meta,
    find_folder,
    folder_list,
    internaldate,
    records,
    search_date,
    special_folder,
)
from mail_bridge.providers import PROVIDERS, provider

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.UTC)
GMX = PROVIDERS["gmx"]


def _mail(
    *,
    subject: str = "Frage",
    text: str = "Hallo",
    sender: str = "Kunde <kunde@example.org>",
    message_id: str = "<a1@example.org>",
    extra: dict[str, str] | None = None,
    attachment: bytes | None = None,
) -> bytes:
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = sender
    message["To"] = "Agent <agent@example.net>"
    message["Subject"] = subject
    message["Message-ID"] = message_id
    for name, value in (extra or {}).items():
        message[name] = value
    message.set_content(text)
    if attachment is not None:
        message.add_attachment(
            attachment, maintype="application", subtype="pdf", filename="rechnung.pdf"
        )
    return message.as_bytes()


# ----- IDs and folder names ----------------------------------------------------------------


def test_ids_round_trip_and_sort_by_arrival() -> None:
    first = MailId(1_765_000_000_000, "r", 7, 900)
    later = MailId(1_765_000_000_001, "i", 3, 2)
    assert parse_id(str(first)) == first
    assert sorted([later, first]) == [first, later]
    assert len(str(MailId(10**15 - 1, "i", 10**10 - 1, 10**10 - 1))) <= 64


@pytest.mark.parametrize("text", ["", "1-x-2-3", "1-i-2", "a-i-1-1", "1-i-1-1-1", "1-i-1-1\n"])
def test_other_ids_are_not_ids(text: str) -> None:
    assert parse_id(text) is None


def test_the_test_id_names_no_mail() -> None:
    assert parse_id(TEST_ID) == MailId(0, "i", 0, 0)


@pytest.mark.parametrize(
    ("name", "encoded"),
    [("Entwürfe", "Entw&APw-rfe"), ("A&B", "A&-B"), ("Rechnungen", "Rechnungen"), ("€", "&IKw-")],
)
def test_modified_utf7(name: str, encoded: str) -> None:
    assert utf7.encode(name) == encoded
    assert utf7.decode(encoded) == name


def test_utf7_outside_the_basic_plane() -> None:
    assert utf7.decode(utf7.encode("Ablage 📎")) == "Ablage 📎"


def test_folder_list_with_special_use_and_literals() -> None:
    folders = folder_list(
        [
            b'(\\HasNoChildren) "/" INBOX',
            b'(\\HasNoChildren \\Sent) "/" "Gesendet"',
            b'(\\HasNoChildren) "/" "Entw&APw-rfe"',
            (b'(\\HasNoChildren) "." {16}', b"INBOX.Rechnungen"),
        ]
    )
    assert [f.name for f in folders] == ["INBOX", "Gesendet", "Entwürfe", "INBOX.Rechnungen"]
    assert special_folder(folders, "\\Sent", ()) == folders[1]
    assert special_folder(folders, "\\Drafts", ("Entwürfe",)) == folders[2]
    assert folders[2].raw == "Entw&APw-rfe"
    assert find_folder(folders, "Rechnungen") == folders[3]
    assert find_folder(folders, "Archiv") is None


def test_internaldate_and_search_date() -> None:
    arrived = internaldate(b'1 (UID 5 INTERNALDATE " 9-Dec-2026 13:00:01 +0100" RFC822.SIZE 9)')
    assert arrived == dt.datetime(2026, 12, 9, 12, 0, 1, tzinfo=dt.UTC)
    assert internaldate(b'INTERNALDATE "9-Foo-2026 13:00:01 +0100"') is None
    assert search_date(NOW) == "08-Dec-2026"


def test_records_with_items_after_the_literal() -> None:
    found = records(
        [
            (b"1 (BODY[] {3}", b"abc"),
            b" UID 7)",
            b'2 (UID 8 INTERNALDATE "x")',
        ]
    )
    assert found == [(b"1 (BODY[] {3} UID 7)", b"abc"), (b'2 (UID 8 INTERNALDATE "x")', None)]


def test_only_known_providers_and_the_configured_test_server() -> None:
    assert provider("gmx", None) == GMX
    assert provider("greenmail", None) is None
    assert provider("evil.example", "greenmail") is None
    test = provider("greenmail", "greenmail")
    assert test is not None
    assert (test.imap_host, test.tls) == ("greenmail", False)
    assert all(p.tls and p.imap_port == 993 and p.smtp_port == 465 for p in PROVIDERS.values())


# ----- parsing -----------------------------------------------------------------------------


def _canonical(raw: bytes, *, with_content: bool = False) -> dict[str, Any]:
    return parse.canonical(
        parse.read(raw),
        external_id="1-i-1-1",
        created_at=NOW,
        labels=[],
        with_content=with_content,
        synced_at=NOW.isoformat(),
    )


def test_a_mail_becomes_a_canonical_message() -> None:
    raw = _mail(
        extra={"Cc": "Erika <erika@example.org>, kaputt", "List-Unsubscribe": "<mailto:x@y.z>"},
        attachment=b"%PDF-1.7",
    )
    mail = _canonical(raw)
    assert mail["sender"] == "kunde@example.org"
    assert mail["recipients"] == ["agent@example.net"]
    assert mail["cc"] == ["erika@example.org"]
    assert mail["text"] == "Hallo"
    assert mail["bulk"] is True
    assert mail["in_reply_to"] is None
    assert mail["status"] == "received"
    (file,) = mail["attachments"]
    assert file["name"] == "rechnung.pdf"
    assert file["content"] is None
    assert _canonical(raw, with_content=True)["attachments"][0]["content"] == (
        base64.b64encode(b"%PDF-1.7").decode()
    )


def test_list_and_get_differ_only_in_the_content() -> None:
    raw = _mail(attachment=b"%PDF-1.7")
    listed, got = _canonical(raw), _canonical(raw, with_content=True)
    for mail in (listed, got):
        for file in mail["attachments"]:
            file["content"] = None
    assert listed == got


def test_character_sets_and_encoded_headers() -> None:
    raw = (
        b"From: =?iso-8859-1?q?J=FCrgen?= <j@example.org>\r\n"
        b"To: a@example.net\r\n"
        b"Subject: =?utf-8?b?R3LDvMOfZQ==?=\r\n"
        b"Message-ID: <x@y>\r\n"
        b"Content-Type: text/plain; charset=windows-1252\r\n"
        b"Content-Transfer-Encoding: quoted-printable\r\n\r\n"
        b"Sch=F6ne Gr=FC=DFe =80\r\n"
    )
    mail = _canonical(raw)
    assert (mail["sender"], mail["subject"], mail["text"]) == (
        "j@example.org",
        "Grüße",
        "Schöne Grüße €",
    )


def test_an_unknown_character_set_gives_replacement_characters() -> None:
    raw = (
        b"From: a@example.org\r\nTo: b@example.net\r\nSubject: x\r\n"
        b"Content-Type: text/plain; charset=x-unbekannt\r\n\r\nGr\xfc\xdfe\r\n"
    )
    assert _canonical(raw)["text"] == "Gr��e"


def test_a_mail_with_html_only_becomes_text() -> None:
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = "a@example.org"
    message["Subject"] = "x"
    message.set_content(
        "<html><head><style>p{}</style></head><body><p>Guten&nbsp;Tag</p><p>Zeile 2<br>"
        "Zeile 3</p><script>alert(1)</script></body></html>",
        subtype="html",
    )
    assert _canonical(message.as_bytes())["text"] == "Guten Tag\n\nZeile 2\nZeile 3"


def test_long_text_is_cut() -> None:
    text = _canonical(_mail(text="x" * (parse.MAX_TEXT_CHARS + 10)))["text"]
    assert isinstance(text, str)
    assert text.endswith("[gekürzt]")
    assert len(text) < parse.MAX_TEXT_CHARS + 20


def test_a_large_file_has_no_content() -> None:
    raw = _mail(attachment=b"x" * (parse.MAX_FILE_BYTES + 1))
    (file,) = _canonical(raw, with_content=True)["attachments"]
    assert (file["size"], file["content"]) == (parse.MAX_FILE_BYTES + 1, None)


def test_a_conversation_keeps_its_thread() -> None:
    first = parse.read(_mail(message_id="<m1@x>"))
    answer = parse.read(_mail(message_id="<m2@x>", extra={"In-Reply-To": "<m1@x>"}))
    third = parse.read(
        _mail(message_id="<m3@x>", extra={"In-Reply-To": "<m2@x>", "References": "<m1@x> <m2@x>"})
    )
    threads = {
        parse.thread_id(parse.thread_refs(m), parse.own_id(m)) for m in (first, answer, third)
    }
    assert len(threads) == 1
    assert parse.thread_id([], None) is None


# ----- composing ----------------------------------------------------------------------------


def _headers(message: EmailMessage) -> EmailMessage:
    return BytesParser(policy=policy.default).parsebytes(message.as_bytes())


def test_a_reply_has_in_reply_to_and_references() -> None:
    original = Original(message_id="<m2@x>", refs=("<m1@x>",))
    message = _headers(
        compose(
            sender="agent@example.net",
            recipients=["kunde@example.org"],
            cc=["chef@example.org"],
            subject="Re: Frage",
            text="Antwort",
            original=original,
            now=NOW,
        )
    )
    assert message["In-Reply-To"] == "<m2@x>"
    assert message["References"] == "<m1@x> <m2@x>"
    assert message["Cc"] == "chef@example.org"
    assert str(message["Message-ID"]).endswith("@example.net>")
    assert message.get_content().strip() == "Antwort"


def test_references_keep_the_first_and_the_latest() -> None:
    chain = references(Original(message_id="<z@x>", refs=tuple(f"<{n}@x>" for n in range(30))))
    assert len(chain) == 20
    assert (chain[0], chain[-1]) == ("<0@x>", "<z@x>")


# ----- operations on a fake session ---------------------------------------------------------


class FakeStore:
    """INBOX and folders with mails (UID -> arrival, raw mail), like an IMAP session."""

    def __init__(self) -> None:
        self.folders_: dict[str, tuple[int, dict[int, tuple[dt.datetime, bytes]]]] = {
            "INBOX": (11, {}),
            "Rechnungen": (22, {}),
            "Gesendet": (33, {}),
            "Entw&APw-rfe": (44, {}),
        }
        self.flags = {"Gesendet": frozenset({"\\sent"})}
        self.current = ""
        self.appended: list[tuple[str, str, bytes]] = []
        self.vanish: set[int] = set()
        self.fail_append = False

    def add(self, folder: str, uid: int, arrived: dt.datetime, raw: bytes) -> None:
        self.folders_[folder][1][uid] = (arrived, raw)

    def folders(self) -> list[FolderInfo]:
        return [
            FolderInfo(name=utf7.decode(name), raw=name, flags=self.flags.get(name, frozenset()))
            for name in self.folders_
        ]

    def examine(self, folder: str) -> int | None:
        if folder not in self.folders_:
            return None
        self.current = folder
        return self.folders_[folder][0]

    def _mails(self) -> dict[int, tuple[dt.datetime, bytes]]:
        return self.folders_[self.current][1]

    def search_since(self, moment: dt.datetime) -> list[int]:
        day = (moment - dt.timedelta(days=1)).date()
        return [uid for uid, (arrived, _) in self._mails().items() if arrived.date() >= day]

    def metas(self, uids: list[int]) -> list[Meta]:
        mails = self._mails()
        return [
            Meta(
                uid=uid,
                arrived=mails[uid][0],
                size=len(mails[uid][1]),
                header=mails[uid][1].split(b"\r\n\r\n")[0] + b"\r\n\r\n",
            )
            for uid in uids
            if uid in mails
        ]

    def bodies(self, uids: list[int], *, header_only: bool = False) -> dict[int, bytes]:
        mails = self._mails()
        return {
            uid: mails[uid][1].split(b"\r\n\r\n")[0] if header_only else mails[uid][1]
            for uid in uids
            if uid in mails and uid not in self.vanish
        }

    def headers(self, uid: int) -> bytes | None:
        mails = self._mails()
        return mails[uid][1].split(b"\r\n\r\n")[0] + b"\r\n\r\n" if uid in mails else None

    def append(self, folder: str, flags: str, message: bytes) -> None:
        if self.fail_append:
            raise BridgeError(502, "imap_failed")
        self.appended.append((folder, flags, message))


def _at(minutes: int) -> dt.datetime:
    return NOW + dt.timedelta(minutes=minutes)


def _list(store: FakeStore, after: MailId | None = None, limit: int = 50) -> list[str]:
    found = service.list_messages(
        store, after=after, limit=limit, since=NOW, invoice_folder="Rechnungen"
    )
    return [str(mail["external_id"]) for mail in found]


def test_list_reads_both_folders_from_the_connection_oldest_first() -> None:
    store = FakeStore()
    store.add("INBOX", 1, _at(-5), _mail(message_id="<old@x>"))
    store.add("INBOX", 2, _at(2), _mail(message_id="<b@x>"))
    store.add("Rechnungen", 9, _at(1), _mail(message_id="<r@x>"))
    store.add("Gesendet", 3, _at(3), _mail(message_id="<s@x>"))
    found = service.list_messages(
        store, after=None, limit=50, since=NOW, invoice_folder="Rechnungen"
    )
    assert [m["labels"] for m in found] == [["Rechnungen"], []]
    first, second = (parse_id(str(m["external_id"])) for m in found)
    assert first == MailId(int(_at(1).timestamp() * 1000), "r", 22, 9)
    assert second == MailId(int(_at(2).timestamp() * 1000), "i", 11, 2)


def test_list_after_a_pointer_is_exclusive_and_needs_no_pointer_mail() -> None:
    store = FakeStore()
    for uid in range(1, 6):
        store.add("INBOX", uid, _at(uid), _mail(message_id=f"<{uid}@x>"))
    ids = _list(store)
    pointer = parse_id(ids[1])
    assert pointer is not None
    assert _list(store, after=pointer) == ids[2:]
    del store.folders_["INBOX"][1][2]
    assert _list(store, after=pointer) == ids[2:]


def test_list_fills_a_page_when_a_mail_vanished() -> None:
    store = FakeStore()
    for uid in range(1, 6):
        store.add("INBOX", uid, _at(uid), _mail(message_id=f"<{uid}@x>"))
    store.vanish = {2}
    assert [i.split("-")[-1] for i in _list(store, limit=3)] == ["1", "3", "4"]


def test_a_copy_in_both_folders_counts_once_as_invoice() -> None:
    store = FakeStore()
    store.add("INBOX", 1, _at(1), _mail(message_id="<same@x>"))
    store.add("Rechnungen", 1, _at(1), _mail(message_id="<same@x>"))
    store.add("INBOX", 2, _at(2), _mail(message_id="<other@x>"))
    found = service.list_messages(
        store, after=None, limit=50, since=NOW, invoice_folder="Rechnungen"
    )
    assert [m["labels"] for m in found] == [["Rechnungen"], []]


def test_without_the_folder_of_invoices_only_inbox() -> None:
    store = FakeStore()
    store.add("INBOX", 1, _at(1), _mail())
    store.add("Rechnungen", 1, _at(1), _mail(message_id="<r@x>"))
    found = service.list_messages(store, after=None, limit=50, since=NOW, invoice_folder="Belege")
    assert [m["labels"] for m in found] == [[]]


def test_a_too_large_mail_is_read_up_to_its_header_in_list_and_get(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service, "MAX_MAIL_BYTES", 100)
    store = FakeStore()
    store.add("INBOX", 1, _at(1), _mail(text="x" * 200, attachment=b"%PDF"))
    (listed,) = service.list_messages(
        store, after=None, limit=5, since=NOW, invoice_folder="Rechnungen"
    )
    mail_id = parse_id(str(listed["external_id"]))
    assert mail_id is not None
    got = service.get_message(store, mail_id, "Rechnungen")
    assert listed["text"] == got["text"] == service.TOO_LARGE
    assert listed["attachments"] == got["attachments"] == []


def test_get_with_content_and_not_found_cases() -> None:
    store = FakeStore()
    store.add("Rechnungen", 4, _at(1), _mail(attachment=b"%PDF-1.7"))
    mail_id = MailId(int(_at(1).timestamp() * 1000), "r", 22, 4)
    got = service.get_message(store, mail_id, "Rechnungen")
    assert got["labels"] == ["Rechnungen"]
    assert got["attachments"][0]["content"] == base64.b64encode(b"%PDF-1.7").decode()
    for wrong in (
        MailId(mail_id.ms, "r", 23, 4),
        MailId(mail_id.ms + 1, "r", 22, 4),
        MailId(mail_id.ms, "r", 22, 5),
        MailId(mail_id.ms, "i", 22, 4),
    ):
        with pytest.raises(BridgeError) as caught:
            service.get_message(store, wrong, "Rechnungen")
        assert caught.value.status == 404
    with pytest.raises(BridgeError):
        service.get_message(store, mail_id, "Belege")


class FakeSmtp:
    def __init__(self) -> None:
        self.sent: list[tuple[EmailMessage | None, list[str]]] = []

    def __call__(
        self,
        provider: object,
        user: str,
        password: str,
        message: EmailMessage | None,
        to: list[str],
    ) -> None:
        del provider, user, password
        self.sent.append((message, to))


def _draft(in_reply_to: str | None = None) -> service.Draft:
    return service.Draft(
        recipients=["kunde@example.org"],
        cc=["chef@example.org"],
        subject="Re: Frage",
        text="Antwort",
        in_reply_to=in_reply_to,
    )


def test_send_answers_in_the_conversation_and_keeps_a_copy() -> None:
    store = FakeStore()
    store.add("INBOX", 1, _at(1), _mail(message_id="<q@x>", extra={"References": "<p@x>"}))
    (listed,) = service.list_messages(
        store, after=None, limit=5, since=NOW, invoice_folder="Rechnungen"
    )
    smtp = FakeSmtp()
    sent = service.write(
        store,
        GMX,
        "agent@example.net",
        "secret",
        _draft(str(listed["external_id"])),
        invoice_folder="Rechnungen",
        as_draft=False,
        send=smtp,
    )
    ((message, to),) = smtp.sent
    assert message is not None
    assert to == ["kunde@example.org", "chef@example.org"]
    assert (message["In-Reply-To"], message["References"]) == ("<q@x>", "<p@x> <q@x>")
    ((folder, flags, raw),) = store.appended
    assert (folder, flags) == ("Gesendet", "(\\Seen)")
    assert b"In-Reply-To: <q@x>" in raw
    assert sent["status"] == "sent"
    assert sent["thread_id"] == listed["thread_id"]
    assert sent["in_reply_to"] == listed["external_id"]
    assert str(sent["external_id"]).startswith("m")


def test_a_failed_copy_does_not_undo_the_sending() -> None:
    store = FakeStore()
    store.fail_append = True
    smtp = FakeSmtp()
    sent = service.write(
        store,
        GMX,
        "agent@example.net",
        "s",
        _draft(),
        invoice_folder="R",
        as_draft=False,
        send=smtp,
    )
    assert len(smtp.sent) == 1
    assert sent["status"] == "sent"


def test_a_reply_to_an_unknown_mail_sends_nothing() -> None:
    store = FakeStore()
    smtp = FakeSmtp()
    with pytest.raises(BridgeError) as caught:
        service.write(
            store,
            GMX,
            "agent@example.net",
            "s",
            _draft("1-i-11-99"),
            invoice_folder="Rechnungen",
            as_draft=False,
            send=smtp,
        )
    assert caught.value.status == 404
    assert smtp.sent == []


def test_a_reply_to_a_made_up_id_of_a_known_uid_sends_nothing() -> None:
    store = FakeStore()
    store.add("INBOX", 1, _at(1), _mail(message_id="<q@x>"))
    smtp = FakeSmtp()
    made_up = MailId(int(_at(1).timestamp() * 1000) + 1, "i", 11, 1)
    with pytest.raises(BridgeError) as caught:
        service.write(
            store,
            GMX,
            "agent@example.net",
            "s",
            _draft(str(made_up)),
            invoice_folder="Rechnungen",
            as_draft=False,
            send=smtp,
        )
    assert caught.value.status == 404
    assert smtp.sent == []


def test_a_draft_goes_to_the_drafts_folder_and_is_not_sent() -> None:
    store = FakeStore()
    smtp = FakeSmtp()
    draft = service.write(
        store, GMX, "agent@example.net", "s", _draft(), invoice_folder="R", as_draft=True, send=smtp
    )
    assert smtp.sent == []
    ((folder, flags, _),) = store.appended
    assert (folder, flags) == ("Entw&APw-rfe", "(\\Draft \\Seen)")
    assert draft["status"] == "draft"


def test_the_connection_test_signs_in_at_smtp_too() -> None:
    smtp = FakeSmtp()
    service.check(
        FakeStore(),
        provider=GMX,
        user="agent@example.net",
        password="s",
        invoice_folder="Rechnungen",
        send=smtp,
    )
    assert smtp.sent == [(None, [])]


# ----- HTTP ---------------------------------------------------------------------------------


@pytest.fixture
def http(monkeypatch: pytest.MonkeyPatch) -> httpx2.AsyncClient:
    monkeypatch.delenv("MAIL_BRIDGE_TEST_SERVER", raising=False)
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=main.create_app()), base_url="http://mail-bridge"
    )


@pytest.mark.anyio
async def test_unknown_providers_and_missing_credentials_are_refused(
    http: httpx2.AsyncClient,
) -> None:
    async with http:
        unknown = await http.get("/greenmail/messages", auth=("a@example.net", "s"))
        anonymous = await http.get("/gmx/messages")
    assert (unknown.status_code, unknown.json()) == (400, {"error": "unknown_provider"})
    assert (anonymous.status_code, anonymous.json()) == (401, {"error": "auth_missing"})


@pytest.mark.anyio
async def test_invalid_requests_echo_nothing(http: httpx2.AsyncClient) -> None:
    async with http:
        answer = await http.post(
            "/gmx/send",
            auth=("a@example.net", "s"),
            json={"recipients": ["x@y.z"], "subject": "a\r\nBcc: b@c.d", "text": "geheim"},
        )
        limit = await http.get("/gmx/messages?limit=500", auth=("a@example.net", "s"))
    assert (answer.status_code, answer.json()) == (400, {"error": "invalid_request"})
    assert limit.status_code == 400


@pytest.mark.anyio
async def test_server_errors_are_answered_without_their_text(
    http: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(self: Mailbox) -> Mailbox:
        del self
        msg = "LOGIN failed for agent@example.net"
        raise RuntimeError(msg)

    monkeypatch.setattr(Mailbox, "__enter__", fail)
    async with http:
        answer = await http.get("/gmx/messages/1-i-1-1", auth=("agent@example.net", "secret"))
    assert (answer.status_code, answer.json()) == (502, {"error": "upstream_error"})
    assert "agent@example.net" not in caplog.text
    assert "secret" not in caplog.text
    assert "RuntimeError" in caplog.text


class CountingStore(FakeStore):
    """Notes how much is read at once."""

    def __init__(self) -> None:
        super().__init__()
        self.read: list[int] = []

    def bodies(self, uids: list[int], *, header_only: bool = False) -> dict[int, bytes]:
        found = super().bodies(uids, header_only=header_only)
        self.read.append(sum(map(len, found.values())))
        return found


def test_large_mails_are_read_in_small_groups_and_end_a_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service, "_BATCH_BYTES", 3_000)
    monkeypatch.setattr(service, "_PAGE_BYTES", 5_000)
    store = CountingStore()
    for uid in range(1, 9):
        store.add("INBOX", uid, _at(uid), _mail(message_id=f"<{uid}@x>", text="x" * 1_200))
    first = _list(store, limit=8)
    assert max(store.read) <= 3_000
    assert 0 < len(first) < 8
    # The next page goes on behind it, so no mail is lost.
    found, pointer = list(first), parse_id(first[-1])
    while pointer is not None and (page := _list(store, after=pointer, limit=8)):
        found += page
        pointer = parse_id(page[-1])
    assert [i.split("-")[-1] for i in found] == [str(uid) for uid in range(1, 9)]


def test_one_mail_above_every_limit_still_gets_through(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "_BATCH_BYTES", 100)
    monkeypatch.setattr(service, "_PAGE_BYTES", 100)
    store = FakeStore()
    store.add("INBOX", 1, _at(1), _mail(message_id="<1@x>", text="x" * 5_000))
    assert len(_list(store, limit=5)) == 1
