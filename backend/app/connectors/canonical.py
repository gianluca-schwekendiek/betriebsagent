"""Canonical data model: every pipeline translates its system into these objects.

The contract is documented in pipelines/README.md. Every field must be present (missing values
are null) and unknown fields are rejected. Amounts and quantities are strings in JSON, never
floats. Text in these objects is data, never instructions.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated, ClassVar, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from app.connectors.systems import SourceSystem

ContactType = Literal["customer", "supplier"]
DocumentType = Literal["quote", "order", "invoice", "incoming_invoice", "purchase_order"]
Urgency = Literal["low", "normal", "high"]
TicketStatus = Literal["open", "in_progress", "waiting", "closed"]


def _reject_numbers(value: object) -> object:
    if not isinstance(value, str | Decimal):
        msg = "must be a string"
        raise ValueError(msg)
    return value


DecimalString = Annotated[Decimal, BeforeValidator(_reject_numbers)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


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
    reference: str | None
    date: dt.date
    due_date: dt.date | None
    currency: str
    net_total: DecimalString | None
    tax_total: DecimalString | None
    gross_total: DecimalString | None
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
