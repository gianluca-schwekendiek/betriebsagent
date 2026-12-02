"""Knowledge source "tickets": paging, versions, text, deletions and errors (fake reader)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest

from app.connectors.interface import NotFoundError, PipelineError, Ticket, TicketComment
from app.knowledge.interface import TICKET_ACCESS, KnowledgeError, TicketSource

pytestmark = pytest.mark.anyio


def _ticket(number: int, **changes: Any) -> Ticket:
    values: dict[str, Any] = {
        "source_system": "mock-tickets",
        "external_id": f"T-{number:04d}",
        "synced_at": datetime.now(UTC),
        "subject": f"Betreff {number}",
        "description": "Beschreibung",
        "category": "delivery",
        "urgency": "normal",
        "status": "open",
        "contact_id": None,
        "assignee": None,
        "comments": (),
    }
    return Ticket.model_validate(values | changes)


class FakeReader:
    def __init__(self, tickets: list[Ticket], error: Exception | None = None) -> None:
        self.tickets = tickets
        self.error = error
        self.pages: list[tuple[str | None, int]] = []

    async def list_tickets(
        self, system: str, after: str | None = None, limit: int = 50
    ) -> list[Ticket]:
        assert system == "mock-tickets"
        self.pages.append((after, limit))
        if self.error is not None:
            raise self.error
        rest = [t for t in self.tickets if after is None or t.external_id > after]
        return rest[:limit]

    async def get_ticket(self, system: str, external_id: str) -> Ticket:
        assert system == "mock-tickets"
        if self.error is not None:
            raise self.error
        for ticket in self.tickets:
            if ticket.external_id == external_id:
                return ticket
        raise NotFoundError(external_id)


def _source(reader: FakeReader) -> TicketSource:
    @asynccontextmanager
    async def open_reader() -> AsyncIterator[Any]:
        yield reader

    return TicketSource(open_reader)


async def test_all_pages_are_read() -> None:
    reader = FakeReader([_ticket(i) for i in range(1, 251)])
    changes = await _source(reader).changes_since(None, {})
    assert len(changes.external_ids) == 250
    assert reader.pages == [(None, 100), ("T-0100", 100), ("T-0200", 100)]


async def test_only_changed_tickets_count_and_gone_ones_are_deleted() -> None:
    reader = FakeReader([_ticket(1), _ticket(2)])
    source = _source(reader)
    known = {
        name: document.version
        for name in (await source.changes_since(None, {})).external_ids
        if (document := await source.fetch(name)) is not None
    }
    # synced_at changes with every read; the version does not.
    reader.tickets = [_ticket(1), _ticket(2, status="closed")]
    assert (await source.changes_since(None, known)).external_ids == ("T-0002",)
    reader.tickets = [_ticket(2, status="closed")]
    assert await source.deletions_since(None, known) == ["T-0001"]


async def test_the_document_text_and_access() -> None:
    comment = TicketComment(
        author="support-1", text="Ersatz ist unterwegs.", created_at=datetime.now(UTC)
    )
    reader = FakeReader([_ticket(7, comments=(comment,))])
    document = await _source(reader).fetch("T-0007")
    assert document is not None
    assert document.access == TICKET_ACCESS
    assert (TICKET_ACCESS.public, TICKET_ACCESS.areas) == (False, ("support",))
    assert document.title == "Ticket T-0007"
    assert document.text.startswith("# Betreff 7\n\nTicket T-0007, Status open")
    assert "## Kommentare\n\nErsatz ist unterwegs." in document.text
    assert await _source(reader).fetch("T-9999") is None


async def test_an_unreachable_ticket_system_stops_the_source() -> None:
    source = _source(FakeReader([], error=PipelineError("down")))
    with pytest.raises(KnowledgeError):
        await source.changes_since(None, {})
    with pytest.raises(KnowledgeError):
        await source.fetch("T-0001")
