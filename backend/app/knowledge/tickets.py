"""Source "tickets": the ticket history of the mock ticket system, read through its pipeline.

The canonical ticket has no change time, so there is no cursor: every run lists all tickets page
by page and compares a hash of their content with the index. Tickets are visible to support only.
"""

import hashlib
import json
from collections.abc import Callable, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Final

from app.connectors.interface import ConnectorError, NotFoundError, SystemReader, Ticket
from app.knowledge.types import AccessTags, Changes, KnowledgeError, SourceDocument

TICKET_SYSTEM: Final = "mock-tickets"
TICKET_SOURCE: Final = "tickets"
TICKET_ACCESS: Final = AccessTags(
    public=False, roles=("employee", "management"), areas=("support",)
)
_PAGE: Final = 100
_MAX_PAGES: Final = 1_000

OpenReader = Callable[[], AbstractAsyncContextManager[SystemReader]]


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
    def __init__(self, open_reader: OpenReader) -> None:
        self._open_reader = open_reader

    @property
    def name(self) -> str:
        return TICKET_SOURCE

    async def _all(self) -> dict[str, Ticket]:
        tickets: dict[str, Ticket] = {}
        after: str | None = None
        try:
            async with self._open_reader() as reader:
                for _ in range(_MAX_PAGES):
                    page = await reader.list_tickets(TICKET_SYSTEM, after, _PAGE)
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
                ticket = await reader.get_ticket(TICKET_SYSTEM, external_id)
        except NotFoundError:
            return None
        except ConnectorError as exc:
            raise KnowledgeError("ticket system not available") from exc
        return SourceDocument(
            external_id=ticket.external_id,
            title=f"Ticket {ticket.external_id}",
            version=_version(ticket),
            access=TICKET_ACCESS,
            text=_text(ticket),
        )
