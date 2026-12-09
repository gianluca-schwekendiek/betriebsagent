"""The only place that writes to external systems, and only for approved actions.

It is called through `ApprovalService.execute_once`, which calls `perform` at most once.
"""

import hashlib
import hmac
import logging
import uuid
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from datetime import date
from typing import Final, assert_never, cast

from pydantic import ValidationError

from app.approvals.interface import (
    ApprovedAction,
    AssignTicketAction,
    BookInvoiceAction,
    CommentTicketAction,
    CreateTicketAction,
    DraftQueryAction,
    PerformResult,
    SendMailAction,
    SetTicketStatusAction,
)
from app.connectors.interface import (
    CanonicalBase,
    ConnectorError,
    DocumentDraft,
    FileUpload,
    InvalidRequestError,
    MessageDraft,
    NotFoundError,
    SourceSystem,
    SystemWriter,
    TicketDraft,
    TicketUpdate,
    WriteNotExecutedError,
    open_writer,
)
from app.core.settings import Settings
from app.workflows.invoices import InvoiceFile

log = logging.getLogger("app.workflows")

OpenWriter = Callable[[Settings], AbstractAsyncContextManager[SystemWriter]]
# The stored file of an invoice case; None if the case is gone.
LoadFile = Callable[[uuid.UUID], Awaitable[InvoiceFile | None]]


class _FileNotSentError(Exception):
    """The file to file with a booking is missing or not the approved one; nothing was sent."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def _approved_file(
    args: BookInvoiceAction, case_id: uuid.UUID, load: LoadFile | None
) -> FileUpload:
    # A booking files the original of its own case, never one of another case.
    if uuid.UUID(args.invoice_id) != case_id:
        raise _FileNotSentError("file_of_other_case")
    stored = None if load is None else await load(case_id)
    if stored is None:
        raise _FileNotSentError("file_missing")
    digest = hashlib.sha256(stored.content).hexdigest()
    if not hmac.compare_digest(digest, args.file_sha256) or stored.sha256 != args.file_sha256:
        raise _FileNotSentError("file_changed")
    return FileUpload(name=args.file_name, media_type=stored.media_type, content=stored.content)


def _booking(args: BookInvoiceAction, file: FileUpload, account: str) -> DocumentDraft:
    """`account`: what the system books the approved account on (decision 0055)."""
    return DocumentDraft.model_validate(
        {
            "number": args.invoice_number,
            "partner_id": args.supplier_id,
            "reference": args.order_reference,
            "date": date.fromisoformat(args.invoice_date),
            "due_date": date.fromisoformat(args.due_date),
            "currency": args.currency,
            "net_total": args.net_total,
            "tax_total": args.tax_total,
            "gross_total": args.gross_total,
            "account": account,
            "lines": [line.model_dump() for line in args.lines],
            "file": file,
        }
    )


# Only these errors prove that nothing was written. Every other error is an unknown outcome.
_NOT_EXECUTED: Final[tuple[tuple[type[ConnectorError], str], ...]] = (
    (NotFoundError, "not_found"),
    (InvalidRequestError, "invalid_request"),
    (WriteNotExecutedError, "pipeline_not_available"),
)


async def _send(
    writer: SystemWriter, system: SourceSystem, action: ApprovedAction, load: LoadFile | None
) -> CanonicalBase:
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
        case BookInvoiceAction() as args:
            file = await _approved_file(args, action.case_id, load)
            try:
                booking = _booking(args, file, action.account_ref or args.account)
            except ValidationError, ValueError:
                # Checked before anything is sent: nothing was written.
                raise _FileNotSentError("invalid_booking") from None
            return await writer.create_document(system, booking)
        case DraftQueryAction() | SendMailAction() as args:
            return await _write_mail(writer, system, args)
        case _:
            assert_never(action.args)


async def _write_mail(
    writer: SystemWriter, system: SourceSystem, args: DraftQueryAction | SendMailAction
) -> CanonicalBase:
    """A query becomes a draft in the mailbox; a mail of the agent goes out only now, after its
    approval (decision 0060)."""
    if isinstance(args, DraftQueryAction):
        query = MessageDraft(recipients=(args.recipient,), subject=args.subject, text=args.text)
        return await writer.create_message(system, query)
    mail = MessageDraft(
        recipients=tuple(args.recipients),
        cc=tuple(args.cc),
        subject=args.subject,
        text=args.text,
        in_reply_to=args.in_reply_to,
    )
    return await writer.send_message(system, mail)


class ActionExecutor:
    """`files` loads the stored file of an invoice case, for bookings (milestone 6)."""

    def __init__(
        self, settings: Settings, open_: OpenWriter = open_writer, files: LoadFile | None = None
    ) -> None:
        self._settings = settings
        self._open = open_
        self._files = files

    async def is_ready(self, system: str) -> bool:
        async with self._open(self._settings) as writer:
            return await writer.is_ready(cast("SourceSystem", system))

    async def perform(self, action: ApprovedAction) -> PerformResult:
        """Send exactly one write. `system` and `args` were checked against the approved format."""
        async with self._open(self._settings) as writer:
            try:
                written = await _send(
                    writer, cast("SourceSystem", action.system), action, self._files
                )
            except _FileNotSentError as exc:
                return PerformResult(outcome="not_executed", code=exc.code)
            except ConnectorError as exc:
                codes = (code for kind, code in _NOT_EXECUTED if isinstance(exc, kind))
                code = next(codes, None)
                log.warning("write failed error=%s", type(exc).__name__)
                if code is None:
                    return PerformResult(outcome="unknown", code="no_valid_response")
                return PerformResult(outcome="not_executed", code=code)
        return PerformResult(outcome="executed", code="ok", external_id=written.external_id)
