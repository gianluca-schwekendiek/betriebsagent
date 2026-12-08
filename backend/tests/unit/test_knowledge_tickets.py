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
    def __init__(
        self, tickets: list[Ticket], error: Exception | None = None, system: str = "mock-tickets"
    ) -> None:
        self.tickets = tickets
        self.error = error
        self.system = system
        self.pages: list[tuple[str | None, int]] = []

    async def list_tickets(
        self, system: str, after: str | None = None, limit: int = 50
    ) -> list[Ticket]:
        assert system == self.system
        self.pages.append((after, limit))
        if self.error is not None:
            raise self.error
        rest = [t for t in self.tickets if after is None or t.external_id > after]
        return rest[:limit]

    async def get_ticket(self, system: str, external_id: str) -> Ticket:
        assert system == self.system
        if self.error is not None:
            raise self.error
        for ticket in self.tickets:
            if ticket.external_id == external_id:
                return ticket
        raise NotFoundError(external_id)


def _source(
    reader: FakeReader, system: str = "mock-tickets", available: Any = None
) -> TicketSource:
    @asynccontextmanager
    async def open_reader() -> AsyncIterator[Any]:
        yield reader

    return TicketSource(open_reader, system, available)


async def test_each_ticket_system_has_its_own_source() -> None:
    """08.12.2026: the tickets of Zammad are in the knowledge as a source of their own."""
    reader = FakeReader([_ticket(2, source_system="zammad", external_id="2")], system="zammad")
    source = _source(reader, "zammad")
    assert source.name == "tickets-zammad"
    assert (await source.changes_since(None, {})).external_ids == ("2",)
    document = await source.fetch("2")
    assert document is not None
    assert document.title == "Zammad-Ticket 2"
    assert _source(FakeReader([], system="jira"), "jira").name == "tickets-jira"


async def test_the_tickets_of_a_system_that_is_no_longer_set_up_leave_the_index() -> None:
    async def only_the_mock() -> set[str]:
        return {"mock-tickets"}

    reader = FakeReader([_ticket(2, source_system="zammad", external_id="2")], system="zammad")
    source = _source(reader, "zammad", only_the_mock)
    assert (await source.changes_since(None, {"2": "old"})).external_ids == ()
    assert await source.deletions_since(None, {"2": "old"}) == ["2"]
    # Nothing was asked from the pipeline of a system that is not set up.
    assert reader.pages == []


async def test_unknown_connections_stop_the_run_and_delete_nothing() -> None:
    async def broken() -> set[str]:
        raise RuntimeError("database gone")

    source = _source(FakeReader([], system="zammad"), "zammad", broken)
    with pytest.raises(KnowledgeError):
        await source.deletions_since(None, {"2": "old"})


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
