"""Incoming invoices (milestone 6, decision 0037): from the upload or the mailbox to a proposal.

The steps of the INTAKE process: read the file in the sandbox, let a model read the fields of a PDF
without XML, check, propose a booking or a query. Every step stores its result before it returns,
so a restart continues with the next one. Nothing here writes to an external system.
"""

import asyncio
import hashlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.interface import AgentStep, ExtractedInvoice, ModelClient
from app.approvals.interface import (
    ACCOUNTING_SYSTEM,
    BOOK_INVOICE,
    DRAFT_QUERY,
    ApprovalService,
    InvalidActionError,
    NewApproval,
    UnsettledApproval,
)
from app.audit.interface import NewEvent, append_event, event_id
from app.connectors.interface import (
    MAX_FILE_BYTES,
    ConnectorError,
    InvalidRequestError,
    Message,
    NotFoundError,
    SourceSystem,
    SystemReader,
    open_reader,
)
from app.core.db import Database
from app.core.settings import Settings
from app.sandbox.interface import (
    RejectedResult,
    SandboxError,
    SandboxRunner,
    StructuredResult,
    TextResult,
)
from app.workflows import invoice_checks as checks
from app.workflows.cases import CaseInfo, CaseService, CaseStatus
from app.workflows.models import Case, Invoice, MailboxState

log = logging.getLogger("app.workflows")

OpenReader = Callable[[Settings], AbstractAsyncContextManager[SystemReader]]

INVOICE_AREA: Final = "finance"
INVOICE_TASK: Final = "invoice"
# Cases from the mailbox belong to no person: this fixed ID has no account and cannot sign in.
MAILBOX_USER: Final = uuid.UUID("5e0b7a1e-0000-4000-8000-00000000ba11")
MAIL_SYSTEM: Final[SourceSystem] = "mock-mail"
CONTACT_SYSTEM: Final[SourceSystem] = "mock-crm"
ORDER_SYSTEM: Final[SourceSystem] = "mock-erp"
ACCOUNTING: Final[SourceSystem] = "mock-accounting"
_RUN_NO: Final = 1
_READ_ATTEMPTS: Final = 3
_SANDBOX_ATTEMPTS: Final = 3
# The longest invoice number a booking can take (BookInvoiceAction, mock accounting).
_MAX_NUMBER: Final = 50
_READ_PAUSE_SECONDS: Final = 10.0
_MAILBOX_PAGE: Final = 20
_MAX_FILE_NAME: Final = 200


class InvalidInvoiceFileError(Exception):
    """Neither a PDF nor XML, empty or too large. Names no content."""


def media_type(content: bytes) -> str | None:
    """By the content, never by the name: PDF or XML, otherwise None."""
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"<":
        return "application/xml"
    return None


def _file_name(name: str) -> str:
    cleaned = "".join(char for char in name if char.isprintable()).strip()
    return (cleaned or "rechnung")[:_MAX_FILE_NAME]


def _fields_from_model(found: ExtractedInvoice) -> dict[str, Any]:
    """The same shape as the fields the sandbox reads from XML."""

    def text(value: object) -> str | None:
        return None if value is None else str(value)

    return {
        "number": found.number,
        # 381: credit note (UNTDID 1001); a person takes it over.
        "type_code": "381" if found.credit_note else "380",
        "issue_date": text(found.issue_date),
        "due_date": text(found.due_date),
        "service_date": text(found.service_date),
        "currency": found.currency,
        "buyer_reference": None,
        "order_reference": found.order_reference,
        "seller": {
            "name": found.seller_name,
            "vat_id": found.seller_vat_id,
            "tax_number": found.seller_tax_number,
            "street": found.seller_street,
            "postal_code": found.seller_postal_code,
            "city": found.seller_city,
            "country": None,
            "email": found.seller_email,
        },
        "net_total": text(found.net_total),
        "tax_total": text(found.tax_total),
        "gross_total": text(found.gross_total),
        "payable": None,
        "tax_rates": [str(rate) for rate in found.tax_rates],
        "lines": [
            {
                "description": line.description,
                "quantity": text(line.quantity),
                "unit_price": text(line.unit_price),
                "net": text(line.net),
                "tax_rate": text(line.tax_rate),
            }
            for line in found.lines
        ],
    }


@dataclass(frozen=True, slots=True, kw_only=True)
class InvoiceDetails:
    """What the web UI shows about an invoice case. Values from outside are data."""

    case_id: uuid.UUID
    source: str
    file_name: str
    media_type: str
    size: int
    sha256: str
    mail_sender: str | None
    read: str | None
    read_reason: str | None
    fields: dict[str, Any] | None
    fields_source: str | None
    supplier: dict[str, Any] | None
    order_total: str | None
    issues: tuple[str, ...]
    proposal: str | None
    query_case_id: uuid.UUID | None


@dataclass(frozen=True, slots=True, kw_only=True)
class InvoiceFile:
    name: str
    media_type: str
    sha256: str
    content: bytes


def _details(invoice: Invoice) -> InvoiceDetails:
    read = invoice.read_result or {}
    return InvoiceDetails(
        case_id=invoice.case_id,
        source=invoice.source,
        file_name=invoice.file_name,
        media_type=invoice.media_type,
        size=invoice.size,
        sha256=invoice.sha256,
        mail_sender=invoice.mail_sender,
        read=read.get("kind"),
        read_reason=read.get("reason") or read.get("extraction"),
        fields=invoice.fields,
        fields_source=invoice.fields_source,
        supplier=invoice.supplier,
        order_total=invoice.order_total,
        issues=tuple(invoice.issues or ()),
        proposal=invoice.proposal,
        query_case_id=invoice.query_case_id,
    )


class InvoiceService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        cases: CaseService,
        approvals: ApprovalService,
        *,
        model_client: ModelClient,
        sandbox: SandboxRunner,
        reader: OpenReader = open_reader,
    ) -> None:
        self._db = db
        self._settings = settings
        self._cases = cases
        self._approvals = approvals
        self._model_client = model_client
        self._sandbox = sandbox
        self._open_reader = reader
        self._tolerance = settings.invoice_po_tolerance_percent

    # ----- intake ---------------------------------------------------------------------

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        request_id: uuid.UUID,
        file_name: str,
        content: bytes,
        source: str = "upload",
        mail_message_id: str | None = None,
        mail_sender: str | None = None,
    ) -> CaseInfo:
        """A case with its file, in one transaction. The same request ID creates no second case.

        Raises InvalidInvoiceFileError for anything but a PDF or XML up to 5 MB.
        """
        kind = media_type(content)
        if kind is None or not 0 < len(content) <= MAX_FILE_BYTES:
            raise InvalidInvoiceFileError
        name = _file_name(file_name)

        async def store(session: AsyncSession, case_id: uuid.UUID) -> None:
            session.add(
                Invoice(
                    case_id=case_id,
                    source=source,
                    file_name=name,
                    media_type=kind,
                    size=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    content=content,
                    mail_message_id=mail_message_id,
                    mail_sender=mail_sender,
                )
            )

        return await self._cases.create(
            user_id=user_id,
            request_id=request_id,
            area=INVOICE_AREA,
            text=f"Eingangsrechnung: {name}",
            task=INVOICE_TASK,
            on_created=store,
            # A mail comes in without any person doing something.
            actor="system" if user_id == MAILBOX_USER else "user",
        )

    async def take_mail(self, message: Message) -> int:
        """One case per PDF or XML attachment; the text of the mail is never processed."""
        created = 0
        for position, attachment in enumerate(message.attachments, start=1):
            content = attachment.content
            if content is None or media_type(content) is None:
                continue
            request_id = uuid.uuid5(MAILBOX_USER, f"{message.external_id}:{position}")
            try:
                await self.create(
                    user_id=MAILBOX_USER,
                    request_id=request_id,
                    file_name=attachment.name,
                    content=content,
                    source="mail",
                    mail_message_id=message.external_id,
                    mail_sender=message.sender[:254],
                )
            except InvalidInvoiceFileError:
                # Too large or empty: skipped, so one attachment never blocks the mailbox.
                log.warning("mail attachment skipped message=%r", message.external_id)
                continue
            created += 1
        return created

    async def read_mailbox(self) -> int:
        """Take new messages from the agent's mailbox; the read position moves only after a
        message's cases exist, so a crash takes a message again (creating is idempotent)."""
        async with self._db.transaction() as s:
            state = await s.get(MailboxState, MAIL_SYSTEM)
            after = state.last_message_id if state is not None else None
        taken = 0
        async with self._open_reader(self._settings) as reader:
            for listed in await reader.list_messages(MAIL_SYSTEM, after, _MAILBOX_PAGE):
                message = await reader.get_message(MAIL_SYSTEM, listed.external_id)
                taken += await self.take_mail(message)
                async with self._db.transaction() as s:
                    row = await s.get(MailboxState, MAIL_SYSTEM, with_for_update=True)
                    if row is None:
                        s.add(MailboxState(system=MAIL_SYSTEM, last_message_id=message.external_id))
                    else:
                        row.last_message_id = message.external_id
        return taken

    # ----- steps of the INTAKE process -------------------------------------------------

    async def _invoice(self, session: AsyncSession, case_id: uuid.UUID) -> Invoice | None:
        return await session.get(Invoice, case_id, with_for_update=True)

    async def read(self, case_id: uuid.UUID) -> str:
        """Step 1: the sandbox reads the file. Its result is untrusted data."""
        async with self._db.transaction() as s:
            invoice = await s.get(Invoice, case_id)
            if invoice is None:
                return "missing"
            if invoice.read_result is not None:
                return str(invoice.read_result.get("kind"))
            content = invoice.content
        result: StructuredResult | TextResult | RejectedResult = RejectedResult(
            kind="rejected", reason="sandbox_unavailable"
        )
        for _attempt in range(_SANDBOX_ATTEMPTS):
            try:
                result = await self._sandbox.read_invoice(content)
                break
            except SandboxError:
                # For example while the runner restarts; a person takes over after the last try.
                continue
        async with self._db.transaction() as s:
            invoice = await self._invoice(s, case_id)
            if invoice is None:
                return "missing"
            invoice.read_result = result.model_dump(mode="json")
            if isinstance(result, StructuredResult):
                invoice.fields = result.invoice.model_dump(mode="json")
                invoice.fields_source = "zugferd" if result.container == "pdf" else "xml"
        return result.kind

    async def extract(self, case_id: uuid.UUID) -> str:
        """Step 2, only for a PDF without XML: the model reads the fields from its text."""
        async with self._db.transaction() as s:
            invoice = await s.get(Invoice, case_id)
            case = await s.get(Case, case_id)
            if invoice is None or case is None:
                return "missing"
            read = invoice.read_result or {}
            if invoice.fields is not None or read.get("kind") != "text":
                return "skipped"
            if "extraction" in read:
                return str(read["extraction"])
            text, area = str(read.get("text", "")), case.area

        async def record(step: AgentStep) -> None:
            await self._cases._record_step(case_id, area, step)

        try:
            extracted = await self._model_client.extract_invoice(text, record)
            code, fields, model = extracted.code, extracted.fields, extracted.model
        except Exception as exc:  # whatever happens, a person takes over
            log.error("extraction failed case_id=%s error=%s", case_id, type(exc).__name__)
            code, fields, model = "agent_error", None, "unknown"
        async with self._db.transaction() as s:
            invoice = await self._invoice(s, case_id)
            case = await s.get(Case, case_id)
            if invoice is None or case is None:
                return "missing"
            invoice.read_result = {**(invoice.read_result or {}), "extraction": code}
            case.model = model
            if fields is not None:
                invoice.fields = _fields_from_model(fields)
                invoice.fields_source = "model"
        return code

    async def _with_reader[T](self, work: Callable[[SystemReader], Awaitable[T]]) -> T:
        """Reads through n8n; a short outage is waited out, then the step fails."""
        for attempt in range(1, _READ_ATTEMPTS + 1):
            try:
                async with self._open_reader(self._settings) as reader:
                    return await work(reader)
            except ConnectorError:
                if attempt == _READ_ATTEMPTS:
                    raise
                await asyncio.sleep(_READ_PAUSE_SECONDS)
        raise AssertionError  # pragma: no cover

    async def _supplier(self, reader: SystemReader, vat_id: str | None) -> checks.Supplier | None:
        if not vat_id:
            return None
        try:
            found = await reader.search_contacts(CONTACT_SYSTEM, vat_id, limit=5)
        except InvalidRequestError:
            return None
        matches = [c for c in found if c.vat_id == vat_id and c.type == "supplier"]
        if len(matches) != 1:
            return None
        (contact,) = matches
        return checks.Supplier(
            id=contact.external_id, name=contact.name, default_account=contact.default_account
        )

    async def _order(self, reader: SystemReader, number: str | None) -> checks.Order | None:
        if not number:
            return None
        try:
            order = await reader.get_document(ORDER_SYSTEM, number)
        except NotFoundError, InvalidRequestError:
            # Unknown, or a value no order number can have.
            return None
        total = sum(
            (line.quantity * line.unit_price for line in order.lines), start=Decimal(0)
        ).quantize(checks.CENT)
        return checks.Order(
            id=order.external_id,
            supplier_id=order.partner_id,
            status=order.status,
            total=total if order.lines else None,
        )

    async def _booked(
        self, reader: SystemReader, number: str | None, supplier: checks.Supplier | None
    ) -> bool:
        if not number or supplier is None or len(number) > _MAX_NUMBER:
            return False
        try:
            found = await reader.search_documents(ACCOUNTING, number)
        except InvalidRequestError:
            return False
        return any(document.partner_id == supplier.id for document in found)

    async def check(self, case_id: uuid.UUID) -> str:
        """Step 3: the checks of the backend, with reads through the pipelines."""
        async with self._db.transaction() as s:
            invoice = await s.get(Invoice, case_id)
            if invoice is None:
                return "missing"
            if invoice.fields is None:
                return "skipped"
            if invoice.issues is not None:
                return "issues" if invoice.issues else "ok"
            fields, sha256 = dict(invoice.fields), invoice.sha256
        if checks.gate(fields) is not None:
            return "skipped"
        seller = fields.get("seller") or {}

        async def read(
            reader: SystemReader,
        ) -> tuple[checks.Supplier | None, checks.Order | None, bool]:
            supplier = await self._supplier(reader, seller.get("vat_id"))
            order = await self._order(reader, fields.get("order_reference"))
            booked = await self._booked(reader, fields.get("number"), supplier)
            return supplier, order, booked

        supplier, order, booked = await self._with_reader(read)
        issues = checks.required_fields(fields) + checks.arithmetic(fields)
        if len(str(fields.get("number") or "")) > _MAX_NUMBER:
            issues.append("invalid_number")
        if supplier is None:
            issues.append("unknown_supplier")
        issues += checks.order_issues(fields, supplier, order, self._tolerance)
        async with self._db.transaction() as s:
            # Only a file that is booked or proposed for booking: a rejected or unreadable one may
            # be sent again.
            same_file = await s.scalar(
                select(Invoice.case_id).where(
                    Invoice.sha256 == sha256,
                    Invoice.case_id != case_id,
                    Invoice.booking_key.is_not(None),
                )
            )
            if booked or same_file is not None:
                issues.append("duplicate")
            invoice = await self._invoice(s, case_id)
            if invoice is None:
                return "missing"
            invoice.supplier = (
                None
                if supplier is None
                else {
                    "id": supplier.id,
                    "name": supplier.name,
                    "default_account": supplier.default_account,
                }
            )
            invoice.order_total = None if order is None or order.total is None else str(order.total)
            invoice.issues = sorted(set(issues))
        return "issues" if issues else "ok"

    async def propose(self, case_id: uuid.UUID) -> str:
        """Step 4: a booking if every check passed, otherwise a query; or a person takes over."""
        async with self._db.transaction() as s:
            case = await s.get(Case, case_id, with_for_update=True)
            invoice = await self._invoice(s, case_id)
            if case is None or invoice is None:
                return "missing"
            if case.status != "new":
                return case.status
            code = self._hand_over_code(invoice)
            if code is None:
                code = await self._propose(s, case, invoice)
            status: CaseStatus = "waiting" if code == "approval_requested" else "needs_human"
            await self._cases._set_status(s, case, status, code, key="result", actor="agent")
            return status

    def _hand_over_code(self, invoice: Invoice) -> str | None:
        read = invoice.read_result or {}
        if read.get("kind") == "rejected":
            return f"file_{read.get('reason')}"[:64]
        if invoice.fields is None:
            return f"extraction_{read.get('extraction', 'missing')}"[:64]
        return checks.gate(invoice.fields)

    async def _propose(self, session: AsyncSession, case: Case, invoice: Invoice) -> str:
        issues = list(invoice.issues or ())
        if not issues:
            try:
                async with session.begin_nested():
                    code = await self._propose_booking(session, case, invoice)
            except IntegrityError:
                # The same supplier and number are already proposed or booked. The rollback of the
                # savepoint expired both rows; load them again before changing them.
                await session.refresh(case)
                await session.refresh(invoice)
                issues = ["duplicate"]
                invoice.issues = issues
            else:
                if code != "approval_requested":
                    invoice.booking_key = None
                return code
        return await self._propose_query(session, case, invoice, issues)

    async def _propose_booking(self, session: AsyncSession, case: Case, invoice: Invoice) -> str:
        fields = invoice.fields or {}
        supplier = invoice.supplier or {}
        accounts = (await self._approvals.current_policy()).invoice_accounts
        account = str(supplier.get("default_account"))
        if account not in accounts:
            account = next(iter(accounts))
        due = checks.due_date(fields, self._settings.invoice_payment_days)
        args = {
            "invoice_id": str(invoice.case_id),
            "supplier_id": supplier.get("id"),
            "supplier_name": str(supplier.get("name") or "")[:200],
            "invoice_number": fields.get("number"),
            "invoice_date": fields.get("issue_date"),
            "due_date": None if due is None else due.isoformat(),
            "order_reference": fields.get("order_reference"),
            "currency": fields.get("currency") or "EUR",
            "net_total": checks.money(fields.get("net_total")),
            "tax_total": checks.money(fields.get("tax_total")),
            "gross_total": checks.money(fields.get("gross_total")),
            "account": account,
            "account_name": accounts[account],
            "lines": checks.booking_lines(fields),
            "file_name": invoice.file_name,
            "file_sha256": invoice.sha256,
        }
        invoice.booking_key = f"{supplier.get('id')}:{str(fields.get('number')).casefold()}"
        invoice.proposal = "book"
        await session.flush()
        reason = "Automatische Prüfung: Pflichtangaben, Beträge, Lieferant und Bestellung passen."
        return await self._request(session, case, BOOK_INVOICE, args, reason)

    async def _propose_query(
        self, session: AsyncSession, case: Case, invoice: Invoice, issues: list[str]
    ) -> str:
        fields = invoice.fields or {}
        recipient = (fields.get("seller") or {}).get("email") or invoice.mail_sender
        if not recipient:
            return "no_recipient"
        subject, text = checks.query_text(fields, issues)
        args = {
            "invoice_id": str(invoice.case_id),
            "recipient": str(recipient),
            "subject": subject,
            "text": text,
        }
        invoice.proposal = "query"
        reason = "Automatische Prüfung: " + ", ".join(issues)
        return await self._request(session, case, DRAFT_QUERY, args, reason)

    async def _request(
        self, session: AsyncSession, case: Case, action: str, args: dict[str, Any], reason: str
    ) -> str:
        new = NewApproval(
            case_id=case.id,
            run_no=_RUN_NO,
            area=case.area,
            action=action,
            system=(await self._approvals.current_policy()).system_for(action),
            args=args,
            reason=reason,
            requested_by=case.requested_by,
        )
        try:
            async with session.begin_nested():
                await self._approvals.create(session, new)
        except InvalidActionError:
            return "invalid_proposal"
        return "approval_requested"

    # ----- after the decision ---------------------------------------------------------

    async def after_settle(
        self, session: AsyncSession, case: Case, seen: UnsettledApproval
    ) -> None:
        """Runs in the settle transaction. A booking that did not happen frees its key; a rejected
        booking leads to a query to the supplier, in a follow-up case (decision 0037)."""
        invoice = await self._invoice(session, case.id)
        if invoice is None or invoice.proposal != "book":
            return
        booked = seen.status == "approved" and seen.final_outcome != "not_executed"
        if not booked:
            invoice.booking_key = None
        if seen.status != "rejected" or invoice.query_case_id is not None:
            return
        fields = invoice.fields or {}
        recipient = (fields.get("seller") or {}).get("email") or invoice.mail_sender
        if not recipient:
            return
        query_id = uuid.uuid5(case.id, "query")
        subject, text = checks.query_text(fields, ["rejected"])
        follow_up = Case(
            id=query_id,
            area=case.area,
            status="new",
            requested_by=case.requested_by,
            request_text=f"Rückfrage nach abgelehnter Buchung: {invoice.file_name}",
            task=INVOICE_TASK,
        )
        session.add(follow_up)
        await session.flush()
        await append_event(
            session,
            NewEvent(
                id=event_id(query_id, "created"),
                case_id=query_id,
                area=case.area,
                kind="case.created",
                actor="system",
                code="after_rejection",
            ),
        )
        invoice.query_case_id = query_id
        args = {"invoice_id": str(invoice.case_id), "recipient": str(recipient)}
        code = await self._request(
            session,
            follow_up,
            DRAFT_QUERY,
            args | {"subject": subject, "text": text},
            "Die Buchung wurde abgelehnt: Rückfrage an den Lieferanten.",
        )
        status: CaseStatus = "waiting" if code == "approval_requested" else "needs_human"
        await self._cases._set_status(session, follow_up, status, code, key="result")

    # ----- reading for the UI, the executor and privacy -------------------------------

    async def details(self, case_id: uuid.UUID) -> InvoiceDetails | None:
        """The caller has checked that the person may see the case."""
        async with self._db.transaction() as s:
            invoice = await s.get(Invoice, case_id)
            if invoice is None:
                parent = await s.scalar(select(Invoice).where(Invoice.query_case_id == case_id))
                invoice = parent
            return None if invoice is None else _details(invoice)

    async def details_many(self, case_ids: list[uuid.UUID]) -> dict[uuid.UUID, InvoiceDetails]:
        """Details of several invoice cases in one query; the caller has checked the areas."""
        if not case_ids:
            return {}
        async with self._db.transaction() as s:
            rows = await s.scalars(select(Invoice).where(Invoice.case_id.in_(case_ids)))
            return {row.case_id: _details(row) for row in rows}

    async def file(self, invoice_id: uuid.UUID) -> InvoiceFile | None:
        async with self._db.transaction() as s:
            invoice = await s.get(Invoice, invoice_id)
            if invoice is None:
                return None
            return InvoiceFile(
                name=invoice.file_name,
                media_type=invoice.media_type,
                sha256=invoice.sha256,
                content=invoice.content,
            )


__all__ = [
    "ACCOUNTING_SYSTEM",
    "INVOICE_AREA",
    "INVOICE_TASK",
    "MAILBOX_USER",
    "InvalidInvoiceFileError",
    "InvoiceDetails",
    "InvoiceFile",
    "InvoiceService",
    "media_type",
]
