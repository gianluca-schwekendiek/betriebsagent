"""Knowledge source "mails" (decision 0060): paging, versions, text without attachment contents,
deletions, mailboxes that are not set up, and errors (fake reader)."""

from collections.abc import AsyncIterator, Collection
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest

from app.connectors.interface import Attachment, Message, NotFoundError, PipelineError
from app.knowledge.interface import MAIL_ACCESS, KnowledgeError, MailSource
from app.knowledge.mails import parse_header, sender_hmac

pytestmark = pytest.mark.anyio

ATTACHMENT = Attachment(
    name="angebot.pdf", media_type="application/pdf", size=3, sha256="x", content=b"abc"
)


def _mail(number: int, **changes: Any) -> Message:
    values: dict[str, Any] = {
        "source_system": "mock-mail",
        "external_id": f"M-{number}",
        "synced_at": datetime.now(UTC),
        "status": "received",
        "sender": "kunde@beispiel.test",
        "recipients": ("postfach@agent.beispiel.test",),
        "cc": (),
        "subject": f"Frage {number}",
        "text": "Wann kommt die Ware?",
        "created_at": datetime(2026, 12, 9, 10, 0, tzinfo=UTC),
        "thread_id": f"M-{number}",
        "in_reply_to": None,
        "bulk": False,
        "labels": (),
        "attachments": (),
    }
    return Message.model_validate(values | changes)


class FakeReader:
    def __init__(self, mails: list[Message], error: Exception | None = None) -> None:
        self.mails = mails
        self.error = error
        self.pages: list[tuple[str | None, int]] = []

    async def list_messages(
        self, system: str, after: str | None = None, limit: int = 50
    ) -> list[Message]:
        assert system == "mock-mail"
        self.pages.append((after, limit))
        if self.error is not None:
            raise self.error
        rest = [m for m in self.mails if after is None or m.external_id > after]
        # A list has no attachment contents, like the pipeline.
        return [
            m.model_copy(
                update={
                    "attachments": tuple(
                        a.model_copy(update={"content": None}) for a in m.attachments
                    )
                }
            )
            for m in rest[:limit]
        ]

    async def get_message(self, system: str, external_id: str) -> Message:
        assert system == "mock-mail"
        if self.error is not None:
            raise self.error
        for mail in self.mails:
            if mail.external_id == external_id:
                return mail
        raise NotFoundError(external_id)


def _source(reader: FakeReader, available: Collection[str] | None = None) -> MailSource:
    @asynccontextmanager
    async def open_reader() -> AsyncIterator[Any]:
        yield reader

    async def systems() -> Collection[str]:
        assert available is not None
        return available

    return MailSource(open_reader, "mock-mail", systems if available is not None else None)


async def test_new_mails_are_found_page_by_page_and_known_ones_are_kept() -> None:
    mails = [_mail(8000 + n) for n in range(1, 151)]
    reader = FakeReader(mails)
    source = _source(reader)
    assert source.name == "mails"
    changes = await source.changes_since(None, {})
    assert len(changes.external_ids) == 150
    # Only an empty page ends the list: a mailbox may send short ones when mails are large.
    assert reader.pages == [(None, 100), ("M-8100", 100), ("M-8150", 100)]
    first = await source.fetch("M-8001")
    assert first is not None
    known = {"M-8001": first.version}
    assert "M-8001" not in (await source.changes_since(None, known)).external_ids


async def test_the_document_has_the_text_and_only_the_names_of_attachments() -> None:
    reader = FakeReader([_mail(8001, cc=("kollegin@beispiel.test",), attachments=(ATTACHMENT,))])
    source = _source(reader)
    document = await source.fetch("M-8001")
    assert document is not None
    assert (document.title, document.access) == ("Mail M-8001: Frage 8001", MAIL_ACCESS)
    assert document.text.splitlines()[0] == "# Frage 8001"
    assert "von kunde@beispiel.test an postfach@agent.beispiel.test, CC kollegin@beispiel.test" in (
        document.text
    )
    assert "Wann kommt die Ware?" in document.text
    assert "Anhänge (nur die Namen): angebot.pdf" in document.text
    assert "abc" not in document.text
    # Listing and reading give the same version, although only reading has the contents.
    changes = await source.changes_since(None, {"M-8001": document.version})
    assert changes.external_ids == ()


async def test_all_employees_may_read_mails() -> None:
    assert not MAIL_ACCESS.public
    assert set(MAIL_ACCESS.roles) == {"employee", "accounting", "management"}
    assert set(MAIL_ACCESS.areas) == {"support", "finance"}


async def test_mails_that_left_the_mailbox_are_deleted_and_drafts_are_never_indexed() -> None:
    reader = FakeReader([_mail(8001), _mail(8002, status="draft")])
    source = _source(reader)
    assert await source.deletions_since(None, {"M-8001": "v", "M-7999": "v"}) == ["M-7999"]
    assert await source.fetch("M-8002") is None
    assert await source.fetch("M-1") is None


async def test_a_mailbox_that_is_not_set_up_has_no_mails() -> None:
    reader = FakeReader([_mail(8001)])
    source = _source(reader, available={"mock-tickets"})
    assert (await source.changes_since(None, {})).external_ids == ()
    assert await source.deletions_since(None, {"M-8001": "v"}) == ["M-8001"]
    assert reader.pages == []


async def test_an_error_of_the_pipeline_stops_the_run_and_deletes_nothing() -> None:
    source = _source(FakeReader([_mail(8001)], error=PipelineError("down")))
    with pytest.raises(KnowledgeError):
        await source.changes_since(None, {})
    with pytest.raises(KnowledgeError):
        await source.deletions_since(None, {"M-8001": "v"})
    with pytest.raises(KnowledgeError):
        await source.fetch("M-8001")


KEY = b"pseudonym-key"


def test_the_pseudonym_of_a_sender_ignores_case_and_spaces() -> None:
    assert sender_hmac(KEY, " Kunde@Beispiel.TEST ") == sender_hmac(KEY, "kunde@beispiel.test")
    assert sender_hmac(KEY, "kunde@beispiel.test") != sender_hmac(KEY, "andere@beispiel.test")
    assert "kunde" not in sender_hmac(KEY, "kunde@beispiel.test")


async def test_the_mails_of_an_erased_sender_stay_out_and_leave_the_index() -> None:
    """Decision 0060: after an erasure only the HMAC of the address is kept; the next run drops
    the sender's mails and never takes them again, while they are still in the mailbox."""
    reader = FakeReader([_mail(8001), _mail(8002, sender="andere@beispiel.test")])

    @asynccontextmanager
    async def open_reader() -> AsyncIterator[Any]:
        yield reader

    async def excluded() -> Collection[str]:
        return {sender_hmac(KEY, "KUNDE@beispiel.test")}

    source = MailSource(
        open_reader,
        "mock-mail",
        excluded=excluded,
        pseudonym=lambda address: sender_hmac(KEY, address),
    )
    assert (await source.changes_since(None, {})).external_ids == ("M-8002",)
    assert await source.deletions_since(None, {"M-8001": "v", "M-8002": "v"}) == ["M-8001"]
    assert await source.fetch("M-8001") is None
    assert await source.fetch("M-8002") is not None


async def test_the_header_line_is_read_back_with_sender_date_and_conversation() -> None:
    """The page Mail reads what the source wrote (decision 0060)."""
    mail = _mail(
        8003,
        recipients=("postfach@agent.beispiel.test", "einkauf@beispiel.test"),
        cc=("kollegin@beispiel.test",),
        thread_id="M-8001",
    )
    document = await _source(FakeReader([mail])).fetch("M-8003")
    assert document is not None
    header = parse_header(document.text.split("\n\n")[1])
    assert header is not None
    assert (header.number, header.sender, header.received, header.thread) == (
        "M-8003",
        "kunde@beispiel.test",
        "2026-12-09",
        "M-8001",
    )
    assert header.recipients == ("postfach@agent.beispiel.test", "einkauf@beispiel.test")
    assert header.cc == ("kollegin@beispiel.test",)
    assert parse_header("# Frage") is None
    assert parse_header("Mail M-1 von a@b.test an c@d.test.") is None
