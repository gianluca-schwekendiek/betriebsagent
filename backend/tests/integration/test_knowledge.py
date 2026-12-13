"""Knowledge base against Postgres: sync, access filter in the query, embeddings and search."""

import asyncio
import hashlib
import json
import math
import re
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import func, select, text

from app.connectors.interface import Message, NotFoundError, SourceSystem, Ticket
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.interface import (
    ACCESS_FILE,
    TICKET_SOURCES,
    AccessTags,
    Changes,
    EmbedKind,
    FileSource,
    KnowledgeError,
    KnowledgeService,
    MailSource,
    Reader,
    SourceDocument,
    TicketSource,
    stored_mails_from,
)
from app.knowledge.models import Chunk, ChunkEmbedding, Document, SyncState
from app.knowledge.service import _lock_key
from tests.integration.helpers import wait_until

pytestmark = pytest.mark.anyio

DATA = Path(__file__).resolve().parents[3] / "data" / "knowledge"
EMPLOYEE_SUPPORT = Reader(roles=("employee",), areas=("support",))
ACCOUNTING = Reader(roles=("accounting",), areas=("finance",))
MANAGEMENT = Reader(roles=("management",), areas=("support", "finance"))
CALLER = Reader(roles=(), areas=(), external=True)


class WordEmbedder:
    """Deterministic test vectors: texts with the same words point in the same direction."""

    def __init__(self, model: str = "test-words", size: int = 64) -> None:
        self._model = model
        self._size = size
        self.calls: list[tuple[int, EmbedKind]] = []

    @property
    def model(self) -> str:
        return self._model

    def _vector(self, value: str) -> list[float]:
        vector = [0.0] * self._size
        for word in re.findall(r"\w+", value.lower()):
            vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % self._size] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    async def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]:
        self.calls.append((len(texts), kind))
        return [self._vector(value) for value in texts]


class GatedEmbedder(WordEmbedder):
    """Holds every call until the test opens the gate, so two runs surely overlap."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = 0
        self.reached = asyncio.Event()
        self.gate = asyncio.Event()

    async def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]:
        self.entered += 1
        self.reached.set()
        await self.gate.wait()
        return await super().embed(texts, kind)


def _write(folder: Path, files: Mapping[str, str], access: Mapping[str, Any]) -> FileSource:
    for name, content in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(content, encoding="utf-8")
    (folder / ACCESS_FILE).write_text(json.dumps({"documents": access}), encoding="utf-8")
    return FileSource(folder, 100_000)


def _service(
    database: Database, migrated: Settings, embedder: WordEmbedder | None = None
) -> KnowledgeService:
    return KnowledgeService(
        database, migrated.model_copy(update={"knowledge_chunk_chars": 400}), embedder
    )


async def _titles(service: KnowledgeService, query: str, reader: Reader) -> set[str]:
    return {hit.external_id for hit in await service.search(query, reader)}


async def _count(database: Database, table: type[Any]) -> int:
    async with database.transaction() as s:
        return (await s.execute(select(func.count()).select_from(table))).scalar_one()


# ----- sync ---------------------------------------------------------------------------


async def test_sync_follows_changes_deletions_and_revoked_rights(
    database: Database, migrated: Settings, tmp_path: Path
) -> None:
    support = {"roles": ["employee"], "areas": ["support"]}
    source = _write(
        tmp_path,
        {
            "retoure.md": "# Retoure\n\nRücksendung binnen 14 Tagen.",
            "toner.md": "# Toner\n\nNur LT20.",
        },
        {"retoure.md": support, "toner.md": support},
    )
    service = _service(database, migrated)
    report = await service.sync(source)
    assert (report.updated, report.deleted, report.failed, report.code) == (2, 0, 0, None)
    assert await _titles(service, "Rücksendung", EMPLOYEE_SUPPORT) == {"retoure.md"}

    # Unchanged: nothing is written again.
    assert (await service.sync(source)).updated == 0

    # Changed text, deleted file, revoked right.
    _write(
        tmp_path,
        {"retoure.md": "# Retoure\n\nRücksendung binnen 30 Tagen."},
        {
            "retoure.md": support,
            "toner.md": {"roles": ["management"], "areas": ["support"]},
        },
    )
    report = await service.sync(source)
    assert (report.updated, report.deleted) == (2, 0)
    hits = await service.search("Rücksendung", EMPLOYEE_SUPPORT)
    assert [hit.content for hit in hits] == ["Rücksendung binnen 30 Tagen."]
    assert await _titles(service, "LT20", EMPLOYEE_SUPPORT) == set()
    assert await _titles(service, "LT20", MANAGEMENT) == {"toner.md"}

    (tmp_path / "toner.md").unlink()
    report = await service.sync(source)
    assert (report.updated, report.deleted) == (0, 1)
    assert await _titles(service, "LT20", MANAGEMENT) == set()
    async with database.transaction() as s:
        state = await s.get_one(SyncState, "files")
        assert (state.code, state.last_success_at is not None) == (None, True)


class OneTicket:
    """A reader of a ticket system with exactly one ticket."""

    def __init__(self, ticket: Ticket) -> None:
        self.ticket = ticket

    async def list_tickets(
        self, system: str, after: str | None = None, limit: int = 50
    ) -> list[Ticket]:
        del system, limit
        return [] if after else [self.ticket]

    async def get_ticket(self, system: str, external_id: str) -> Ticket:
        del system, external_id
        return self.ticket


def _one_ticket(system: str) -> Any:
    ticket = Ticket(
        source_system=cast("SourceSystem", system),
        external_id="SCRUM-1" if system == "jira" else "2",
        synced_at=datetime.now(UTC),
        subject="Drucker defekt",
        description="Der Drucker druckt nicht.",
        category=None,
        urgency="normal",
        status="open",
        contact_id=None,
        assignee=None,
        comments=(),
    )

    @asynccontextmanager
    async def reader() -> AsyncIterator[OneTicket]:
        yield OneTicket(ticket)

    return reader


async def test_the_tickets_of_every_ticket_system_are_stored_in_the_index(
    database: Database, migrated: Settings
) -> None:
    """08.12.2026: each ticket source has a name the index accepts (`source_format`). With a
    hyphen the first run on the server failed with an IntegrityError."""
    for system in TICKET_SOURCES:
        source = TicketSource(_one_ticket(system), system)
        report = await _service(database, migrated, WordEmbedder()).sync(source)
        assert (report.code, report.updated) == (None, 1), system
    async with database.transaction() as s:
        stored = set(await s.scalars(select(Document.source)))
    assert set(TICKET_SOURCES.values()) <= stored


class Mailbox:
    """A mailbox reader with the given received mails (decision 0060)."""

    def __init__(self, mails: list[Message]) -> None:
        self.mails = mails

    async def list_messages(
        self, system: str, after: str | None = None, limit: int = 50
    ) -> list[Message]:
        del system, limit
        return [] if after else list(self.mails)

    async def get_message(self, system: str, external_id: str) -> Message:
        del system
        for mail in self.mails:
            if mail.external_id == external_id:
                return mail
        raise NotFoundError(external_id)


def _reader_of(mailbox: Mailbox) -> Any:
    @asynccontextmanager
    async def reader() -> AsyncIterator[Mailbox]:
        yield mailbox

    return reader


def _mail(number: str, subject: str) -> Message:
    return Message(
        source_system="mock-mail",
        external_id=number,
        synced_at=datetime.now(UTC),
        status="received",
        sender="kunde@beispiel.test",
        recipients=("postfach@agent.beispiel.test",),
        cc=(),
        subject=subject,
        text="Bitte liefern Sie die Ware bis Freitag.",
        created_at=datetime.now(UTC),
        thread_id=number,
        in_reply_to=None,
        bulk=False,
        labels=(),
        attachments=(),
    )


async def test_mails_are_stored_for_all_employees_but_never_for_callers(
    database: Database, migrated: Settings
) -> None:
    """Decision 0060: the rights filter of the query lets every employee read the mails of the
    agent's mailbox, an external caller none; a mail that left the mailbox leaves the index."""
    mailbox = Mailbox([_mail("M-8001", "Lieferung Freitag"), _mail("M-8002", "Rückruf")])
    service = _service(database, migrated, WordEmbedder())
    source = MailSource(_reader_of(mailbox), "mock-mail")
    report = await service.sync(source)
    assert (report.code, report.updated) == (None, 2)
    for person in (EMPLOYEE_SUPPORT, ACCOUNTING, MANAGEMENT):
        assert await _titles(service, "Freitag", person) == {"M-8001", "M-8002"}
    assert await _titles(service, "Freitag", CALLER) == set()
    async with database.transaction() as s:
        assert set(await s.scalars(select(Document.source))) == {"mails"}
    # The page Mail reads the mails from the index, newest first, with the same rights.
    listed = await service.mails(EMPLOYEE_SUPPORT)
    assert {(m.external_id, m.sender, m.thread) for m in listed} == {
        ("M-8001", "kunde@beispiel.test", "M-8001"),
        ("M-8002", "kunde@beispiel.test", "M-8002"),
    }
    assert listed[0].text.startswith("Bitte liefern Sie die Ware bis Freitag.")
    assert {m.subject for m in listed} == {"Lieferung Freitag", "Rückruf"}
    assert await service.mails(CALLER) == []
    # An export reads what the index holds (decision 0060), in any case of letters.
    exported = await stored_mails_from(database, " KUNDE@beispiel.test ")
    assert [mail["external_id"] for mail in exported] == ["M-8001", "M-8002"]
    assert "Bitte liefern Sie die Ware bis Freitag." in exported[0]["text"]
    assert await stored_mails_from(database, "%@beispiel.test") == []
    mailbox.mails = mailbox.mails[:1]
    assert (await service.sync(source)).deleted == 1
    assert await _titles(service, "Freitag", MANAGEMENT) == {"M-8001"}


async def test_removing_the_entry_removes_the_document_and_its_chunks(
    database: Database, migrated: Settings, tmp_path: Path
) -> None:
    source = _write(tmp_path, {"a.md": "Alpha"}, {"a.md": {"public": True}})
    service = _service(database, migrated, WordEmbedder())
    await service.sync(source)
    assert await service.embed_missing() == 1
    _write(tmp_path, {}, {})
    assert (await service.sync(source)).deleted == 1
    assert [await _count(database, t) for t in (Document, Chunk, ChunkEmbedding)] == [0, 0, 0]


async def test_the_example_data_is_indexed_without_the_draft(
    database: Database, migrated: Settings
) -> None:
    service = _service(database, migrated)
    report = await service.sync(FileSource(DATA, 5_000_000))
    assert (report.updated, report.failed, report.code) == (13, 0, None)
    assert await _titles(service, "Preisliste Entwurf", MANAGEMENT) == set()
    # PDF and DOCX are searchable like Markdown.
    assert await _titles(service, "Gutschriften", EMPLOYEE_SUPPORT) == {"support/kulanzregeln.pdf"}
    assert await _titles(service, "Preiserhöhung", MANAGEMENT) == {
        "leitung/preisstrategie-2027.docx"
    }


class FailingSource:
    """Delivers one broken document; with `error`, the listing itself fails."""

    def __init__(self, *, error: bool = False) -> None:
        self.error = error

    @property
    def name(self) -> str:
        return "failing"

    async def changes_since(self, cursor: str | None, known: Mapping[str, str]) -> Changes:
        del cursor, known
        if self.error:
            raise KnowledgeError("listing failed")
        return Changes(external_ids=("a-unspeicherbar", "gut", "kaputt"), cursor="neu")

    async def fetch(self, external_id: str) -> SourceDocument | None:
        if external_id == "kaputt":
            raise ValueError("broken")
        return SourceDocument(
            external_id=external_id,
            # The database refuses this title: storing fails, not reading.
            title="Un\x00speicherbar" if external_id == "a-unspeicherbar" else "Gut",
            version="1",
            access=AccessTags(public=True, roles=(), areas=()),
            text="Inhalt",
        )

    async def deletions_since(self, cursor: str | None, known: Mapping[str, str]) -> list[str]:
        del cursor, known
        return []


async def test_a_broken_document_keeps_the_cursor_and_the_others_are_indexed(
    database: Database, migrated: Settings
) -> None:
    service = _service(database, migrated)
    report = await service.sync(FailingSource())
    # One document fails while it is read, one while it is stored; the third is indexed anyway.
    assert (report.updated, report.failed) == (1, 2)
    async with database.transaction() as s:
        state = await s.get_one(SyncState, "failing")
        assert (state.cursor, state.code, state.last_success_at) == (None, "fetch_failed", None)
    report = await service.sync(FailingSource(error=True))
    assert report.code == "source_error"
    # The document that was read stays searchable.
    assert await _titles(service, "Inhalt", CALLER) == {"gut"}


async def test_the_status_of_each_source_names_the_last_run_and_its_documents(
    database: Database, migrated: Settings, tmp_path: Path
) -> None:
    support = {"roles": ["employee"], "areas": ["support"]}
    source = _write(
        tmp_path,
        {"a.md": "# A\n\nEins.", "b.md": "# B\n\nZwei."},
        {"a.md": support, "b.md": support},
    )
    service = _service(database, migrated)
    await service.sync(source)
    (tmp_path / "b.md").unlink()
    await service.sync(source)
    await service.sync(FailingSource())
    await service.sync(FailingSource(error=True))

    status = {entry.source: entry for entry in await service.source_status()}
    files = status["files"]
    assert (files.documents, files.updated, files.deleted, files.failed) == (1, 0, 1, 0)
    assert (files.code, files.last_success_at is not None) == (None, True)
    failing = status["failing"]
    # The listing failed: this run changed nothing it could count; the earlier document stays.
    assert (failing.documents, failing.updated, failing.deleted, failing.failed) == (
        1,
        None,
        None,
        None,
    )
    assert (failing.code, failing.last_success_at) == ("source_error", None)


async def test_only_one_sync_of_a_source_runs_at_a_time(
    database: Database, migrated: Settings, tmp_path: Path
) -> None:
    source = _write(tmp_path, {"a.md": "Alpha"}, {"a.md": {"public": True}})
    service = _service(database, migrated)
    async with database.engine.connect() as other:
        await other.scalar(select(func.pg_advisory_lock(_lock_key("files"))))
        assert (await service.sync(source)).code == "busy"
        await other.scalar(select(func.pg_advisory_unlock(_lock_key("files"))))
    assert (await service.sync(source)).updated == 1


# ----- access filter ------------------------------------------------------------------


async def test_a_role_without_the_right_finds_nothing(
    database: Database, migrated: Settings
) -> None:
    service = _service(database, migrated, WordEmbedder())
    await service.sync(FileSource(DATA, 5_000_000))
    await service.embed_missing()
    query = "Skonto Zahlungsziel Mahngebühr"
    assert await _titles(service, query, ACCOUNTING) >= {"finanzen/zahlungsbedingungen-intern.md"}
    # Same words, but the support employee and the caller may not read finance documents.
    for reader in (EMPLOYEE_SUPPORT, CALLER, Reader(roles=("accounting",), areas=("support",))):
        found = await _titles(service, query, reader)
        assert not any(name.startswith(("finanzen/", "leitung/")) for name in found)
    # Words of the management document may find public chunks, never the document itself.
    found = await _titles(service, "Preiserhöhung Kopierpapier", ACCOUNTING)
    assert "leitung/preisstrategie-2027.docx" not in found
    assert "leitung/preisstrategie-2027.docx" in await _titles(
        service, "Preiserhöhung Kopierpapier", MANAGEMENT
    )
    # External callers see public documents only, whatever roles they claim.
    claimed = Reader(roles=("management",), areas=("support", "finance"), external=True)
    assert all(name.startswith("oeffentlich/") for name in await _titles(service, "Toner", claimed))


async def test_the_filter_is_part_of_the_query(database: Database, migrated: Settings) -> None:
    """With one candidate per search part, a filter applied afterwards would leave nothing.

    The finance chunk ranks first for the query. Because the filter is part of the query, the
    support employee still gets the best chunk they may read.
    """
    settings = migrated.model_copy(
        update={"knowledge_search_candidates": 1, "knowledge_max_distance": 2.0}
    )
    service = KnowledgeService(database, settings, WordEmbedder())
    await service.sync(FileSource(DATA, 5_000_000))
    await service.embed_missing()
    query = "Konto 6815 Bürobedarf Porto Versandkosten"
    top = await service.search(query, MANAGEMENT)
    assert top[0].external_id == "finanzen/kontenrahmen-auszug.pdf"
    hits = await service.search(query, EMPLOYEE_SUPPORT)
    assert hits
    assert all(not hit.external_id.startswith(("finanzen/", "leitung/")) for hit in hits)


# ----- embeddings ---------------------------------------------------------------------


async def test_embeddings_are_added_once_per_model_and_used_by_the_search(
    database: Database, migrated: Settings, tmp_path: Path
) -> None:
    source = _write(
        tmp_path,
        {
            "a.md": "Kopierpapier liefern wir in zwei Werktagen.",
            "b.md": "Der Drucker braucht Toner.",
        },
        {"a.md": {"public": True}, "b.md": {"public": True}},
    )
    embedder = WordEmbedder()
    service = _service(database, migrated, embedder)
    await service.sync(source)
    assert await service.embed_missing() == 2
    assert await service.embed_missing() == 0
    # Found by meaning only: the query shares words with the chunk, but the full-text
    # stemmer would not match the made-up word.
    hits = await service.search("Kopierpapier Werktagen xyzunbekannt", CALLER)
    assert hits[0].external_id == "a.md"

    # Another model adds its own rows; the old ones stay until the documents change.
    other = _service(database, migrated, WordEmbedder(model="test-other", size=32))
    assert await other.embed_missing() == 2
    assert await _count(database, ChunkEmbedding) == 4
    assert (await other.search("Drucker Toner", CALLER))[0].external_id == "b.md"


async def _waiting_advisory_locks(database: Database) -> int:
    async with database.engine.connect() as connection:
        query = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")
        return int(await connection.scalar(query))


async def test_only_one_run_embeds_at_a_time(
    database: Database, migrated: Settings, tmp_path: Path
) -> None:
    """The background runs of all sources start together; each chunk is still embedded once.

    Without the lock, the second run read the same missing chunks and paid for them again.
    """
    source = _write(
        tmp_path,
        {"a.md": "Alpha", "b.md": "Beta"},
        {"a.md": {"public": True}, "b.md": {"public": True}},
    )
    embedder = GatedEmbedder()
    first = _service(database, migrated, embedder)
    second = _service(database, migrated, embedder)
    await first.sync(source)
    running = asyncio.create_task(first.embed_missing())
    waiting: asyncio.Task[int] | None = None

    async def second_run_decided() -> bool:
        # Either the second run waits for the lock, or it reaches the embedder as well.
        return embedder.entered > 1 or await _waiting_advisory_locks(database) > 0

    try:
        async with asyncio.timeout(10):
            await embedder.reached.wait()
        waiting = asyncio.create_task(second.embed_missing())
        await wait_until(second_run_decided, seconds=10)
        assert embedder.entered == 1, "the second run embedded the same chunks"
    finally:
        embedder.gate.set()
        done = await asyncio.gather(running, *([waiting] if waiting is not None else []))
    assert done == [2, 0]
    assert embedder.entered == 1
    assert await _count(database, ChunkEmbedding) == 2


async def test_search_without_embedder_uses_full_text(
    database: Database, migrated: Settings, tmp_path: Path
) -> None:
    source = _write(tmp_path, {"a.md": "Rücksendungen sind kostenlos."}, {"a.md": {"public": True}})
    service = _service(database, migrated)
    await service.sync(source)
    # German stemming: "Rücksendung" matches "Rücksendungen".
    assert await _titles(service, "Rücksendung", CALLER) == {"a.md"}
    assert await _titles(service, "", CALLER) == set()
