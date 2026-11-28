"""Request and response bodies. Field names are system-specific on purpose, not canonical."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Priority = Literal["low", "normal", "high"]
TicketState = Literal["open", "in_progress", "waiting", "closed"]


class Out(BaseModel):
    """Decimal values are serialized as JSON strings, so amounts never become floats."""

    model_config = ConfigDict(from_attributes=True)


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page[T](BaseModel):
    items: list[T]


class ContactOut(Out):
    contact_no: str
    record_type: str
    company_name: str
    street: str
    postal_code: str
    city: str
    country_code: str
    tax_id: str | None
    email: str | None
    phone: str | None


class ArticleOut(Out):
    sku: str
    title: str
    unit: str
    sales_price: Decimal
    stock_qty: int


class PurchaseOrderLineOut(Out):
    line_no: int
    sku: str
    quantity: int
    purchase_price: Decimal


class PurchaseOrderOut(Out):
    po_number: str
    supplier_no: str
    order_date: date
    order_state: str
    currency: str
    lines: list[PurchaseOrderLineOut]


class DocumentLineOut(Out):
    line_no: int
    line_text: str
    quantity: int
    unit_price: Decimal
    tax_rate: Decimal


class DocumentOut(Out):
    doc_id: str
    doc_type: str
    doc_number: str
    partner_no: str
    po_number: str | None
    doc_date: date
    due_date: date
    net_total: Decimal
    tax_total: Decimal
    gross_total: Decimal
    currency: str
    posting_state: str
    lines: list[DocumentLineOut]


class CommentOut(Out):
    id: int
    author: str
    body: str
    created_at: datetime


class TicketOut(Out):
    ticket_no: str
    title: str
    body: str
    topic: str
    priority: str
    state: str
    contact_no: str | None
    assignee: str | None
    created_at: datetime
    updated_at: datetime
    comments: list[CommentOut]


class TicketIn(In):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=20_000)
    topic: str = Field(default="general", min_length=1, max_length=30)
    priority: Priority = "normal"
    contact_no: str | None = Field(default=None, max_length=20)


class CommentIn(In):
    author: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=20_000)


class TicketPatch(In):
    """Only the fields that are sent change; `assignee: null` removes the assignment."""

    state: TicketState | None = None
    assignee: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if not self.model_fields_set:
            msg = "at least one field is required"
            raise ValueError(msg)
        if "state" in self.model_fields_set and self.state is None:
            msg = "state must not be null"
            raise ValueError(msg)
        return self
