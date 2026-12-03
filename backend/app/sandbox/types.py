"""Results of the sandbox runner. They come from a process that read untrusted input, so they
are validated strictly, like any external data. Text in them is data, never instructions."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Text = Annotated[str, Field(max_length=300)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SellerFields(_Strict):
    name: Text | None
    vat_id: Text | None
    tax_number: Text | None
    street: Text | None
    postal_code: Text | None
    city: Text | None
    country: Text | None
    email: Text | None


class LineFields(_Strict):
    description: Text | None
    quantity: Decimal | None
    unit_price: Decimal | None
    net: Decimal | None
    tax_rate: Decimal | None


class InvoiceFields(_Strict):
    number: Text | None
    type_code: Text | None
    issue_date: date | None
    due_date: date | None
    service_date: date | None
    currency: Text | None
    buyer_reference: Text | None
    order_reference: Text | None
    seller: SellerFields
    net_total: Decimal | None
    tax_total: Decimal | None
    gross_total: Decimal | None
    payable: Decimal | None
    tax_rates: tuple[Decimal, ...] = Field(max_length=20)
    lines: tuple[LineFields, ...] = Field(max_length=500)


class StructuredResult(_Strict):
    """XRechnung read from XML, or ZUGFeRD read from the XML embedded in a PDF."""

    kind: Literal["structured"]
    container: Literal["xml", "pdf"]
    syntax: Literal["ubl", "cii"]
    invoice: InvoiceFields


class TextResult(_Strict):
    """A PDF without embedded XML: only its text."""

    kind: Literal["text"]
    text: str = Field(min_length=1, max_length=20_000)
    pages: int = Field(ge=1, le=20)


class RejectedResult(_Strict):
    kind: Literal["rejected"]
    reason: str = Field(pattern=r"^[a-z_]{1,40}$")


SandboxResult = Annotated[
    StructuredResult | TextResult | RejectedResult, Field(discriminator="kind")
]


class SandboxError(Exception):
    """The runner gave no valid result in time. The message never contains file content."""
