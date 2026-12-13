"""Canonical data model: every pipeline translates its system into these objects.

The contract is documented in pipelines/README.md. Every field must be present (missing values
are null) and unknown fields are rejected. Amounts and quantities are strings in JSON, never
floats. Text in these objects is data, never instructions.
"""

import base64
import binascii
import datetime as dt
from decimal import Decimal
from typing import Annotated, Any, ClassVar, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    model_validator,
)

from app.connectors.systems import SourceSystem

ContactType = Literal["customer", "supplier"]
DocumentType = Literal["quote", "order", "invoice", "incoming_invoice", "purchase_order"]
Urgency = Literal["low", "normal", "high"]
TicketStatus = Literal["open", "in_progress", "waiting", "closed"]
MessageStatus = Literal["received", "draft", "sent"]
# Files up to 5 MB, as for knowledge files and in the mock systems.
MAX_FILE_BYTES = 5_000_000


def _reject_numbers(value: object) -> object:
    if not isinstance(value, str | Decimal):
        msg = "must be a string"
        raise ValueError(msg)
    return value


DecimalString = Annotated[Decimal, BeforeValidator(_reject_numbers)]


def _decode_file(value: object) -> bytes:
    """Base64 in JSON; bytes stay bytes. Checked after decoding."""
    if isinstance(value, str):
        try:
            value = base64.b64decode(value, validate=True)
        except binascii.Error as exc:
            msg = "invalid base64"
            raise ValueError(msg) from exc
    if not isinstance(value, bytes):
        msg = "must be a base64 string"
        raise ValueError(msg)
    if not 0 < len(value) <= MAX_FILE_BYTES:
        msg = f"must be 1 to {MAX_FILE_BYTES} bytes"
        raise ValueError(msg)
    return value


def _encode_file(value: bytes) -> str:
    return base64.b64encode(value).decode()


# File content: bytes in Python, base64 in JSON.
FileContent = Annotated[
    bytes, BeforeValidator(_decode_file), PlainSerializer(_encode_file, return_type=str)
]


def _without_nul(value: object) -> object:
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list | tuple):
        return [_without_nul(item) for item in value]
    return value


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="before")
    @classmethod
    def _storable(cls, data: Any) -> Any:
        """Text without NUL characters: the database stores none. Objects inside have their own
        check."""
        if not isinstance(data, dict):
            return data
        return {name: _without_nul(value) for name, value in data.items()}


class CanonicalBase(_Model):
    """Common fields; `object_name` is the object's name in pipeline requests."""

    object_name: ClassVar[str]

    source_system: SourceSystem
    external_id: str = Field(min_length=1)
    synced_at: AwareDatetime


class Address(_Model):
    street: str | None
    postal_code: str | None
    city: str | None
    country: str | None


class Contact(CanonicalBase):
    object_name: ClassVar[str] = "contact"

    name: str
    type: ContactType
    address: Address
    vat_id: str | None
    default_account: str | None


class Article(CanonicalBase):
    object_name: ClassVar[str] = "article"

    number: str
    name: str
    unit: str
    price: DecimalString
    currency: str
    stock: DecimalString


class DocumentLine(_Model):
    position: int
    article_number: str | None
    description: str | None
    quantity: DecimalString
    unit_price: DecimalString
    tax_rate: DecimalString | None


class Document(CanonicalBase):
    object_name: ClassVar[str] = "document"

    type: DocumentType
    number: str
    status: str
    partner_id: str
    # The partner's VAT ID where the system names it: systems have IDs of their own, so the
    # backend links a partner across systems by it (decision 0055).
    partner_vat_id: str | None
    reference: str | None
    date: dt.date
    due_date: dt.date | None
    currency: str
    net_total: DecimalString | None
    tax_total: DecimalString | None
    gross_total: DecimalString | None
    account: str | None
    file: str | None
    lines: tuple[DocumentLine, ...]


class TicketComment(_Model):
    author: str
    text: str
    created_at: AwareDatetime


class Ticket(CanonicalBase):
    object_name: ClassVar[str] = "ticket"

    subject: str
    description: str
    category: str | None
    urgency: Urgency
    status: TicketStatus
    contact_id: str | None
    assignee: str | None
    comments: tuple[TicketComment, ...]


class Attachment(_Model):
    name: str
    media_type: str
    size: int
    sha256: str
    content: FileContent | None


class Message(CanonicalBase):
    """A message in a mailbox: received, a draft that has not been sent, or sent (decision 0060)."""

    object_name: ClassVar[str] = "message"

    status: MessageStatus
    sender: str
    recipients: tuple[str, ...]
    cc: tuple[str, ...]
    subject: str
    text: str
    created_at: AwareDatetime
    # The conversation of the message and the message it answers, as IDs of the system.
    thread_id: str | None
    in_reply_to: str | None
    # A mass mailing (List-Unsubscribe or Precedence bulk/list): no reply is suggested.
    bulk: bool
    # Labels or folders of the mailbox, e.g. Gmail's "Rechnungen"; empty if the system has none.
    labels: tuple[str, ...]
    attachments: tuple[Attachment, ...]
    # The mailbox's own sender check (DMARC) passed for the domain of `sender` (decision 0063).
    # Without it, a contact's level `own` does not apply. Missing counts as not passed.
    authenticated: bool = False


class Task(CanonicalBase):
    """No pipeline yet."""

    object_name: ClassVar[str] = "task"

    title: str
    project: str | None
    assignee: str | None
    due_date: dt.date | None
    status: str


class Appointment(CanonicalBase):
    """No pipeline yet."""

    object_name: ClassVar[str] = "appointment"

    starts_at: AwareDatetime
    ends_at: AwareDatetime
    participants: tuple[str, ...]
    location: str | None
    reference: str | None


class TicketDraft(_Model):
    """A ticket to be created."""

    subject: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=20_000)
    category: str = Field(default="general", min_length=1, max_length=30)
    urgency: Urgency = "normal"
    contact_id: str | None = None


class TicketUpdate(_Model):
    """Only the fields that are set change; `assignee=None` removes the assignment."""

    status: TicketStatus | None = None
    assignee: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if not self.model_fields_set:
            msg = "at least one field is required"
            raise ValueError(msg)
        if "status" in self.model_fields_set and self.status is None:
            msg = "status must not be null"
            raise ValueError(msg)
        return self


class FileUpload(_Model):
    """A file sent along with a write, for example the original of a booked invoice."""

    name: str = Field(min_length=1, max_length=200)
    media_type: str = Field(min_length=1, max_length=100)
    content: FileContent


class BookingLine(_Model):
    description: str = Field(min_length=1, max_length=200)
    quantity: DecimalString
    unit_price: DecimalString
    tax_rate: DecimalString


class DocumentDraft(_Model):
    """An incoming invoice to book; the system files its original in the same step."""

    type: Literal["incoming_invoice"] = "incoming_invoice"
    number: str = Field(min_length=1, max_length=50)
    # Up to 64 characters: Lexware Office's contacts and categories are UUIDs (decision 0055).
    partner_id: str = Field(min_length=1, max_length=64)
    reference: str | None = Field(max_length=20)
    date: dt.date
    due_date: dt.date
    currency: str = Field(min_length=3, max_length=3)
    net_total: DecimalString
    tax_total: DecimalString
    gross_total: DecimalString
    account: str = Field(min_length=1, max_length=64)
    lines: tuple[BookingLine, ...] = Field(max_length=500)
    file: FileUpload


# One address without name, spaces or separators: nothing in it can start another header line.
MailAddress = Annotated[str, Field(pattern=r"^[^@\s,;<>]{1,64}@[^@\s,;<>]{1,189}$")]


class MessageDraft(_Model):
    """A mail from the agent's mailbox: `create_message` files it as a draft, `send_message`
    sends it (decision 0060)."""

    recipients: tuple[MailAddress, ...] = Field(min_length=1, max_length=20)
    cc: tuple[MailAddress, ...] = Field(default=(), max_length=20)
    subject: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=20_000)
    # Sent as an answer in the conversation of this message of the mailbox (its external ID).
    in_reply_to: str | None = Field(default=None, min_length=1, max_length=100)
