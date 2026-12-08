"""Sources of tickets: the ticket history of each ticket system, read through its pipeline.

"tickets" is the mock ticket system; Jira and Zammad have their own sources (08.12.2026), so the
tickets of every connected system are in the knowledge, whichever system the actions use. The
canonical ticket has no change time, so there is no cursor: every run lists all tickets page by
page and compares a hash of their content with the index. Tickets are visible to support only.
"""

import hashlib
import json
from collections.abc import Awaitable, Callable, Collection, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Final, cast

from app.connectors.interface import (
    ConnectorError,
    NotFoundError,
    SourceSystem,
    SystemReader,
    Ticket,
)
from app.knowledge.types import AccessTags, Changes, KnowledgeError, SourceDocument

TICKET_SYSTEM: Final = "mock-tickets"
TICKET_SOURCE: Final = "tickets"
# The source of each ticket system in the index (08.12.2026). Source names are lower-case letters
# and underscores (check `source_format` of knowledge.documents).
TICKET_SOURCES: Final[Mapping[str, str]] = {
    "mock-tickets": TICKET_SOURCE,
    "jira": "tickets_jira",
    "zammad": "tickets_zammad",
}
_TITLE_PREFIX: Final[Mapping[str, str]] = {
    "mock-tickets": "Ticket",
    "jira": "Jira-Ticket",
    "zammad": "Zammad-Ticket",
}
TICKET_ACCESS: Final = AccessTags(
    public=False, roles=("employee", "management"), areas=("support",)
)
_PAGE: Final = 100
_MAX_PAGES: Final = 1_000

OpenReader = Callable[[], AbstractAsyncContextManager[SystemReader]]
# The systems that are set up now, from the connections of the page Pipelines (decision 0053).
AvailableSystems = Callable[[], Awaitable[Collection[str]]]


def _version(ticket: Ticket) -> str:
    content = ticket.model_dump(mode="json", exclude={"synced_at"})
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def _text(ticket: Ticket) -> str:
    lines = [
        f"# {ticket.subject}",
        f"Ticket {ticket.external_id}, Status {ticket.status}, Dringlichkeit {ticket.urgency}, "
        f"Kategorie {ticket.category or 'keine'}.",
        ticket.description,
    ]
    if ticket.comments:
        lines.append("## Kommentare")
        lines.extend(comment.text for comment in ticket.comments)
    return "\n\n".join(line for line in lines if line)


class TicketSource:
    """`available` names the systems that are set up now. A system that is no longer set up
    has no tickets, so they leave the index with the next run, as for any source; an error of
    the pipeline stops the run and deletes nothing. Without `available`, the system is read."""

    def __init__(
        self,
        open_reader: OpenReader,
        system: str = TICKET_SYSTEM,
        available: AvailableSystems | None = None,
    ) -> None:
        self._open_reader = open_reader
        self._system = cast("SourceSystem", system)
        self._name = TICKET_SOURCES[system]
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

    async def _all(self) -> dict[str, Ticket]:
        tickets: dict[str, Ticket] = {}
        if not await self._set_up():
            return tickets
        after: str | None = None
        try:
            async with self._open_reader() as reader:
                for _ in range(_MAX_PAGES):
                    page = await reader.list_tickets(self._system, after, _PAGE)
                    tickets.update((ticket.external_id, ticket) for ticket in page)
                    if len(page) < _PAGE:
                        return tickets
                    after = page[-1].external_id
        except ConnectorError as exc:
            raise KnowledgeError("ticket system not available") from exc
        raise KnowledgeError("too many tickets")

    async def changes_since(self, cursor: str | None, known: Mapping[str, str]) -> Changes:
        current = await self._all()
        changed = tuple(
            sorted(name for name, ticket in current.items() if known.get(name) != _version(ticket))
        )
        return Changes(external_ids=changed, cursor=cursor)

    async def deletions_since(self, cursor: str | None, known: Mapping[str, str]) -> list[str]:
        del cursor  # no history: compare the ticket system with the index
        return sorted(set(known) - set(await self._all()))

    async def fetch(self, external_id: str) -> SourceDocument | None:
        try:
            async with self._open_reader() as reader:
                ticket = await reader.get_ticket(self._system, external_id)
        except NotFoundError:
            return None
        except ConnectorError as exc:
            raise KnowledgeError("ticket system not available") from exc
        return SourceDocument(
            external_id=ticket.external_id,
            title=f"{_TITLE_PREFIX[self._system]} {ticket.external_id}",
            version=_version(ticket),
            access=TICKET_ACCESS,
            text=_text(ticket),
        )
