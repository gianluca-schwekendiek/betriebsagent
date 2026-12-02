"""The only place that writes to external systems, and only for approved actions.

It is called through `ApprovalService.execute_once`, which calls `perform` at most once.
"""

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Final, assert_never, cast

from app.approvals.interface import (
    ApprovedAction,
    AssignTicketAction,
    CommentTicketAction,
    CreateTicketAction,
    PerformResult,
    SetTicketStatusAction,
)
from app.connectors.interface import (
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    SourceSystem,
    SystemWriter,
    Ticket,
    TicketDraft,
    TicketUpdate,
    WriteNotExecutedError,
    open_writer,
)
from app.core.settings import Settings

log = logging.getLogger("app.workflows")

OpenWriter = Callable[[Settings], AbstractAsyncContextManager[SystemWriter]]

# Only these errors prove that nothing was written. Every other error is an unknown outcome.
_NOT_EXECUTED: Final[tuple[tuple[type[ConnectorError], str], ...]] = (
    (NotFoundError, "not_found"),
    (InvalidRequestError, "invalid_request"),
    (WriteNotExecutedError, "pipeline_not_available"),
)


async def _send(writer: SystemWriter, system: SourceSystem, action: ApprovedAction) -> Ticket:
    """One write call for the approved action."""
    match action.args:
        case CreateTicketAction() as args:
            draft = TicketDraft(
                subject=args.subject,
                description=args.description,
                category=args.category,
                urgency=args.urgency,
                contact_id=args.contact_id,
            )
            return await writer.create_ticket(system, draft)
        case CommentTicketAction() as args:
            return await writer.comment_ticket(system, args.ticket_id, args.text)
        case SetTicketStatusAction() as args:
            return await writer.update_ticket(
                system, args.ticket_id, TicketUpdate(status=args.status)
            )
        case AssignTicketAction() as args:
            change = TicketUpdate(assignee=args.assignee_id)
            return await writer.update_ticket(system, args.ticket_id, change)
        case _:
            assert_never(action.args)


class ActionExecutor:
    def __init__(self, settings: Settings, open_: OpenWriter = open_writer) -> None:
        self._settings = settings
        self._open = open_

    async def is_ready(self, system: str) -> bool:
        async with self._open(self._settings) as writer:
            return await writer.is_ready(cast("SourceSystem", system))

    async def perform(self, action: ApprovedAction) -> PerformResult:
        """Send exactly one write. `system` and `args` were checked against the approved format."""
        async with self._open(self._settings) as writer:
            try:
                ticket = await _send(writer, cast("SourceSystem", action.system), action)
            except ConnectorError as exc:
                codes = (code for kind, code in _NOT_EXECUTED if isinstance(exc, kind))
                code = next(codes, None)
                log.warning("write failed error=%s", type(exc).__name__)
                if code is None:
                    return PerformResult(outcome="unknown", code="no_valid_response")
                return PerformResult(outcome="not_executed", code=code)
        return PerformResult(outcome="executed", code="ok", external_id=ticket.external_id)
