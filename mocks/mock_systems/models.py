"""Tables of the mock systems: one Postgres schema per system, no foreign keys across systems."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import DateTime, ForeignKey, Numeric, Sequence, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SCHEMAS: Final = ("crm", "erp", "accounting", "tickets")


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
    lines: Mapped[list[AccountingDocumentLine]] = relationship(
        order_by="AccountingDocumentLine.line_no"
    )


class AccountingDocumentLine(Base):
    __tablename__ = "document_lines"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    doc_id: Mapped[str] = mapped_column(ForeignKey("accounting.documents.doc_id"), primary_key=True)
    line_no: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    line_text: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))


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
