"""Tables of the mock systems: one Postgres schema per system, no foreign keys across systems."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    Sequence,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SCHEMAS: Final = ("crm", "erp", "accounting", "tickets", "mail", "zammad")


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class CrmContact(Base):
    __tablename__ = "contacts"
    __table_args__ = {"schema": "crm"}  # noqa: RUF012

    contact_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    record_type: Mapped[str] = mapped_column(String(20))
    company_name: Mapped[str] = mapped_column(String(200))
    street: Mapped[str] = mapped_column(String(200))
    postal_code: Mapped[str] = mapped_column(String(10))
    city: Mapped[str] = mapped_column(String(100))
    country_code: Mapped[str] = mapped_column(String(2))
    tax_id: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(40))
    # Expense account proposed for incoming invoices of a supplier (milestone 6).
    default_account: Mapped[str | None] = mapped_column(String(10))


class ErpArticle(Base):
    __tablename__ = "articles"
    __table_args__ = {"schema": "erp"}  # noqa: RUF012

    sku: Mapped[str] = mapped_column(String(20), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(10))
    sales_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    stock_qty: Mapped[int]


class ErpPurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = {"schema": "erp"}  # noqa: RUF012

    po_number: Mapped[str] = mapped_column(String(20), primary_key=True)
    supplier_no: Mapped[str] = mapped_column(String(20))
    order_date: Mapped[date]
    order_state: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    lines: Mapped[list[ErpPurchaseOrderLine]] = relationship(
        order_by="ErpPurchaseOrderLine.line_no"
    )


class ErpPurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = {"schema": "erp"}  # noqa: RUF012

    po_number: Mapped[str] = mapped_column(
        ForeignKey("erp.purchase_orders.po_number"), primary_key=True
    )
    line_no: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    sku: Mapped[str] = mapped_column(ForeignKey("erp.articles.sku"))
    quantity: Mapped[int]
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))


class AccountingDocument(Base):
    __tablename__ = "documents"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    doc_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(30))
    # Not unique on purpose: duplicate detection belongs to the invoice workflow (M6).
    doc_number: Mapped[str] = mapped_column(String(50), index=True)
    partner_no: Mapped[str] = mapped_column(String(20))
    po_number: Mapped[str | None] = mapped_column(String(20))
    doc_date: Mapped[date]
    due_date: Mapped[date]
    net_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tax_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    gross_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    posting_state: Mapped[str] = mapped_column(String(20))
    account: Mapped[str | None] = mapped_column(String(10))
    lines: Mapped[list[AccountingDocumentLine]] = relationship(
        order_by="AccountingDocumentLine.line_no"
    )
    file: Mapped[AccountingDocumentFile | None] = relationship()


class AccountingDocumentLine(Base):
    __tablename__ = "document_lines"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    doc_id: Mapped[str] = mapped_column(ForeignKey("accounting.documents.doc_id"), primary_key=True)
    line_no: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    line_text: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))


# Seeded documents end at D-6006; booked ones start well above.
document_no_seq = Sequence(
    "document_no_seq", start=7001, schema="accounting", metadata=Base.metadata
)


class AccountingDocumentFile(Base):
    """The filed original of a booked document (one file per document)."""

    __tablename__ = "document_files"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    doc_id: Mapped[str] = mapped_column(ForeignKey("accounting.documents.doc_id"), primary_key=True)
    file_name: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)


# Seeded tickets end at T-5012; new ones start well above.
ticket_no_seq = Sequence("ticket_no_seq", start=5101, schema="tickets", metadata=Base.metadata)


class SupportTicket(Base):
    __tablename__ = "tickets"
    __table_args__ = {"schema": "tickets"}  # noqa: RUF012

    ticket_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(String(30))
    priority: Mapped[str] = mapped_column(String(10))
    state: Mapped[str] = mapped_column(String(20))
    contact_no: Mapped[str | None] = mapped_column(String(20))
    assignee: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    comments: Mapped[list[TicketComment]] = relationship(order_by="TicketComment.id")


class TicketComment(Base):
    __tablename__ = "comments"
    __table_args__ = {"schema": "tickets"}  # noqa: RUF012

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_no: Mapped[str] = mapped_column(ForeignKey("tickets.tickets.ticket_no"), index=True)
    author: Mapped[str] = mapped_column(String(100))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# The mailbox starts empty; messages are numbered from M-8001.
message_no_seq = Sequence("message_no_seq", start=8001, schema="mail", metadata=Base.metadata)


class MailMessage(Base):
    """A message in the agent's mailbox: received in `inbox`, a draft in `drafts`, or sent in
    `sent` (decision 0060). A conversation carries the number of its first message."""

    __tablename__ = "messages"
    __table_args__ = {"schema": "mail"}  # noqa: RUF012

    message_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    folder: Mapped[str] = mapped_column(String(10), index=True)
    sender: Mapped[str] = mapped_column(String(254))
    recipients: Mapped[list[str]] = mapped_column(JSON)
    cc: Mapped[list[str]] = mapped_column(JSON, default=list)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    thread_no: Mapped[str] = mapped_column(String(20))
    in_reply_to: Mapped[str | None] = mapped_column(String(20))
    # A mass mailing, as if it had a List-Unsubscribe header.
    bulk: Mapped[bool] = mapped_column(Boolean, default=False)
    # The mailbox's sender check passed (decision 0063); set by the test helper only.
    authenticated: Mapped[bool] = mapped_column(Boolean, default=False)
    labels: Mapped[list[str]] = mapped_column(JSON, default=list)
    attachments: Mapped[list[MailAttachment]] = relationship(order_by="MailAttachment.position")


class MailAttachment(Base):
    __tablename__ = "attachments"
    __table_args__ = {"schema": "mail"}  # noqa: RUF012

    message_no: Mapped[str] = mapped_column(
        ForeignKey("mail.messages.message_no"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    file_name: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)


# A small Zammad (decision 0053): tickets with numeric IDs and articles. Seeded tickets end at 4,
# articles at 6; new ones start well above.
zammad_ticket_seq = Sequence("ticket_id_seq", start=101, schema="zammad", metadata=Base.metadata)
zammad_article_seq = Sequence("article_id_seq", start=1001, schema="zammad", metadata=Base.metadata)


class ZammadTicket(Base):
    __tablename__ = "tickets"
    __table_args__ = {"schema": "zammad"}  # noqa: RUF012

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    group: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(30))
    priority: Mapped[str] = mapped_column(String(20))
    # 1 is Zammad's system user "-": the ticket has no owner.
    owner_id: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ZammadArticle(Base):
    __tablename__ = "ticket_articles"
    __table_args__ = {"schema": "zammad"}  # noqa: RUF012

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("zammad.tickets.id"), index=True)
    body: Mapped[str] = mapped_column(Text)
    internal: Mapped[bool] = mapped_column(Boolean, default=False)
    sender: Mapped[str] = mapped_column(String(20))
    created_by_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# A small Lexware Office (decision 0055): vouchers booked through the Public API and their files.
# The contacts are those of the mock CRM; there are no example vouchers.
class LexwareVoucher(Base):
    __tablename__ = "vouchers"
    __table_args__ = {"schema": "lexware"}  # noqa: RUF012

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    voucher_type: Mapped[str] = mapped_column(String(30))
    voucher_status: Mapped[str] = mapped_column(String(20))
    voucher_number: Mapped[str] = mapped_column(String(50), index=True)
    voucher_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    contact_id: Mapped[str | None] = mapped_column(String(36))
    contact_name: Mapped[str | None] = mapped_column(String(200))
    tax_type: Mapped[str] = mapped_column(String(10))
    total_gross: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total_tax: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    remark: Mapped[str | None] = mapped_column(Text)
    # amount, taxAmount, taxRatePercent, categoryId per item, as sent.
    items: Mapped[list[dict[str, object]]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    files: Mapped[list[LexwareVoucherFile]] = relationship(order_by="LexwareVoucherFile.created_at")


class LexwareVoucherFile(Base):
    __tablename__ = "voucher_files"
    __table_args__ = {"schema": "lexware"}  # noqa: RUF012

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    voucher_id: Mapped[str] = mapped_column(ForeignKey("lexware.vouchers.id"), index=True)
    file_name: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(100))
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# A small Gmail (decision 0060): messages with labels, threads and attachments, starting empty.
# IDs are 16 random hex digits like Gmail's, so a read position never meets a new mail after a
# reset of the mocks; the test helper delivers mails from outside.


class GmailMessage(Base):
    __tablename__ = "messages"
    __table_args__ = {"schema": "gmail"}  # noqa: RUF012

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(16), index=True)
    label_ids: Mapped[list[str]] = mapped_column(JSON)
    # Milliseconds since the epoch, as Gmail's `internalDate`.
    internal_date: Mapped[int] = mapped_column(BigInteger)
    sender: Mapped[str] = mapped_column(String(320))
    recipients: Mapped[list[str]] = mapped_column(JSON)
    cc: Mapped[list[str]] = mapped_column(JSON)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    message_id_header: Mapped[str] = mapped_column(String(300))
    in_reply_to_header: Mapped[str | None] = mapped_column(String(300))
    references_header: Mapped[str | None] = mapped_column(Text)
    list_unsubscribe: Mapped[bool] = mapped_column(Boolean, default=False)
    attachments: Mapped[list[GmailAttachment]] = relationship(order_by="GmailAttachment.position")


class GmailAttachment(Base):
    __tablename__ = "attachments"
    __table_args__ = {"schema": "gmail"}  # noqa: RUF012

    message_id: Mapped[str] = mapped_column(ForeignKey("gmail.messages.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    attachment_id: Mapped[str] = mapped_column(String(64), unique=True)
    filename: Mapped[str] = mapped_column(String(200))
    mime_type: Mapped[str] = mapped_column(String(100))
    content: Mapped[bytes] = mapped_column(LargeBinary)
