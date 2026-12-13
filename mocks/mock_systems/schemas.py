"""Request and response bodies. Field names are system-specific on purpose, not canonical."""

import base64
import binascii
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer, model_validator

Priority = Literal["low", "normal", "high"]
TicketState = Literal["open", "in_progress", "waiting", "closed"]
# Files up to 5 MB, as for knowledge files; base64 in JSON.
MAX_FILE_BYTES = 5_000_000


def _decode_base64(value: object) -> bytes:
    if not isinstance(value, str):
        msg = "must be a base64 string"
        raise ValueError(msg)
    try:
        data = base64.b64decode(value, validate=True)
    except binascii.Error as exc:
        msg = "invalid base64"
        raise ValueError(msg) from exc
    if not 0 < len(data) <= MAX_FILE_BYTES:
        msg = f"must be 1 to {MAX_FILE_BYTES} bytes"
        raise ValueError(msg)
    return data


def _encode_base64(value: bytes) -> str:
    return base64.b64encode(value).decode()


# Incoming file content: base64 in JSON, checked after decoding.
Base64In = Annotated[bytes, BeforeValidator(_decode_base64)]
# Outgoing file content: bytes from the database, base64 in JSON.
Base64Out = Annotated[bytes, PlainSerializer(_encode_base64, return_type=str)]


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
    default_account: str | None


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


class FileOut(Out):
    file_name: str
    media_type: str
    size: int
    sha256: str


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
    account: str | None
    lines: list[DocumentLineOut]
    file: FileOut | None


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


class FileIn(In):
    file_name: str = Field(min_length=1, max_length=200)
    media_type: str = Field(min_length=1, max_length=100)
    content: Base64In


class DocumentLineIn(In):
    line_text: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=0)
    unit_price: Decimal = Field(max_digits=12, decimal_places=2)
    tax_rate: Decimal = Field(ge=0, max_digits=5, decimal_places=2)


class DocumentIn(In):
    """An incoming invoice to book; the original is filed with it in the same transaction."""

    doc_number: str = Field(min_length=1, max_length=50)
    partner_no: str = Field(min_length=1, max_length=20)
    po_number: str | None = Field(max_length=20)
    doc_date: date
    due_date: date
    net_total: Decimal = Field(max_digits=12, decimal_places=2)
    tax_total: Decimal = Field(max_digits=12, decimal_places=2)
    gross_total: Decimal = Field(max_digits=12, decimal_places=2)
    currency: str = Field(min_length=3, max_length=3)
    account: str = Field(min_length=1, max_length=10)
    lines: list[DocumentLineIn] = Field(max_length=500)
    file: FileIn


class AttachmentOut(Out):
    position: int
    file_name: str
    media_type: str
    size: int
    sha256: str


class AttachmentWithContentOut(AttachmentOut):
    content: Base64Out


class MessageOut(Out):
    message_no: str
    folder: str
    sender: str
    recipients: list[str]
    cc: list[str]
    subject: str
    body: str
    created_at: datetime
    thread_no: str
    in_reply_to: str | None
    bulk: bool
    authenticated: bool
    labels: list[str]
    attachments: list[AttachmentOut]


class MessageWithContentOut(MessageOut):
    attachments: list[AttachmentWithContentOut]  # type: ignore[assignment]


Address = Annotated[str, Field(min_length=3, max_length=254)]


class InboxMessageIn(In):
    """Test helper: a message that arrives in the agent's mailbox, possibly as an answer."""

    sender: str = Field(min_length=3, max_length=254)
    cc: list[Address] = Field(default_factory=list, max_length=20)
    subject: str = Field(max_length=300)
    body: str = Field(default="", max_length=20_000)
    in_reply_to: str | None = Field(default=None, max_length=20)
    bulk: bool = False
    # The sender check of the mailbox passed for the sender's domain (decision 0063).
    authenticated: bool = False
    labels: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=20
    )
    attachments: list[FileIn] = Field(default_factory=list, max_length=10)


class OutgoingIn(In):
    """A draft to file or a mail to send from the agent's mailbox."""

    recipients: list[Address] = Field(min_length=1, max_length=20)
    cc: list[Address] = Field(default_factory=list, max_length=20)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20_000)
    in_reply_to: str | None = Field(default=None, max_length=20)
