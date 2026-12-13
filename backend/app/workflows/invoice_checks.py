"""Checks of an incoming invoice and the texts that follow from them. Pure functions, no I/O.

The checks are business rules of the backend: not in n8n and not in the model (CLAUDE.md). The list
of required fields is a simplified reading of § 14 UStG, not a legal review (decision 0037).
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Final

CENT: Final = Decimal("0.01")
# Invoice type codes (UNTDID 1001) that are booked as an invoice; 381 is a credit note.
INVOICE_TYPES: Final = frozenset({"380", "384", "389", "326", "875", "876", "877"})
ORDER_STATES: Final = frozenset({"open", "received"})
# Tax rates in percent that need no second look; a person looks at any other one.
USUAL_TAX_RATES: Final = frozenset({Decimal(0), Decimal(7), Decimal(19)})

# Shown in the query to the supplier; one sentence per finding.
ISSUE_TEXTS: Final[dict[str, str]] = {
    "missing_number": "Die Rechnungsnummer fehlt.",
    "missing_issue_date": "Das Rechnungsdatum fehlt.",
    "missing_service_date": "Das Leistungs- oder Lieferdatum fehlt.",
    "missing_seller": "Name oder Anschrift des Rechnungsstellers fehlen.",
    "missing_tax_id": "Es fehlt die USt-IdNr. oder die Steuernummer des Rechnungsstellers.",
    "missing_amounts": "Nettobetrag, Steuerbetrag oder Gesamtbetrag fehlen.",
    "missing_tax_rate": "Der Steuersatz fehlt.",
    "sum_mismatch": "Nettobetrag und Umsatzsteuer ergeben nicht den Gesamtbetrag.",
    "tax_mismatch": "Der Steuerbetrag passt nicht zum Steuersatz.",
    "lines_mismatch": "Die Summe der Positionen weicht vom Nettobetrag ab.",
    "unusual_tax_rate": "Die Rechnung nennt einen anderen Steuersatz als 0, 7 oder 19 Prozent.",
    "tax_not_verifiable": (
        "Die Rechnung nennt mehrere Steuersätze, und der Steuerbetrag lässt sich aus den "
        "Positionen nicht nachrechnen."
    ),
    "line_mismatch": (
        "Bei mindestens einer Position ergibt Menge mal Einzelpreis nicht den Nettobetrag, zum "
        "Beispiel wegen einer Preisbasis oder eines Rabatts."
    ),
    "duplicate": "Eine Rechnung mit dieser Nummer liegt uns bereits vor.",
    "unknown_supplier": "Wir können die Rechnung keinem uns bekannten Lieferanten zuordnen.",
    "missing_order": "Die Rechnung nennt keine Bestellnummer.",
    "unknown_order": "Die angegebene Bestellnummer ist uns nicht bekannt.",
    "order_other_supplier": "Die angegebene Bestellung stammt von einem anderen Lieferanten.",
    "order_closed": "Die angegebene Bestellung ist bereits abgeschlossen.",
    "amount_differs": "Der Rechnungsbetrag weicht von unserer Bestellung ab.",
    "order_without_total": (
        "Zur angegebenen Bestellung liegt uns kein Bestellwert vor, mit dem wir den "
        "Rechnungsbetrag vergleichen können."
    ),
    "order_exceeded": (
        "Zusammen mit anderen Rechnungen zu dieser Bestellung ist der Bestellwert überschritten."
    ),
    "invalid_amounts": "Beträge sind mit mehr als zwei Nachkommastellen angegeben.",
    "invalid_number": "Die Rechnungsnummer ist länger als 50 Zeichen.",
}
# Shown to the person who decides about a booking.
BOOKING_REASON: Final = (
    "Automatische Prüfung: Pflichtangaben, Beträge, Lieferant und Bestellung passen. "
    "Die Bankverbindung ist nicht geprüft."
)
REJECTED_TEXT: Final = (
    "Die Rechnung wurde bei der Prüfung nicht freigegeben. [Bitte den Grund vor dem Versand "
    "ergänzen.]"
)


def decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def vat_key(value: str) -> str:
    """A VAT ID for comparing: without spaces, in capitals."""
    return "".join(value.split()).upper()


@dataclass(frozen=True, slots=True, kw_only=True)
class Supplier:
    """A supplier found by the VAT ID of the invoice."""

    id: str
    name: str
    default_account: str | None
    vat_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Order:
    id: str
    supplier_id: str
    status: str
    total: Decimal | None
    # The supplier's VAT ID, if the order system names it (decision 0055).
    supplier_vat_id: str | None = None


def same_supplier(order: Order, supplier: Supplier) -> bool:
    """By the VAT ID where the order system names one: the systems have IDs of their own
    (decision 0055). Otherwise by the ID, as the mocks share their IDs."""
    if order.supplier_vat_id is not None:
        return supplier.vat_id is not None and vat_key(order.supplier_vat_id) == vat_key(
            supplier.vat_id
        )
    return order.supplier_id == supplier.id


def money(value: Any) -> str | None:
    """An amount with exactly two decimals; None if it is missing or has more decimals."""
    number = decimal(value)
    if number is None or number != number.quantize(CENT):
        return None
    return str(number.quantize(CENT))


def gate(fields: dict[str, Any]) -> str | None:
    """Invoices a person handles: credit notes, negative totals and other currencies (decision
    0037)."""
    type_code = fields.get("type_code")
    if type_code is not None and type_code not in INVOICE_TYPES:
        return "not_an_invoice_type"
    totals = [decimal(fields.get(key)) for key in ("net_total", "gross_total")]
    if any(value is not None and value < 0 for value in totals):
        return "negative_amount"
    currency = fields.get("currency")
    if currency is not None and currency != "EUR":
        return "foreign_currency"
    return None


def required_fields(fields: dict[str, Any]) -> list[str]:
    seller = fields.get("seller") or {}
    issues = []
    if not fields.get("number"):
        issues.append("missing_number")
    if not day(fields.get("issue_date")):
        issues.append("missing_issue_date")
    if not day(fields.get("service_date")):
        issues.append("missing_service_date")
    if not seller.get("name") or not (seller.get("street") or seller.get("city")):
        issues.append("missing_seller")
    if not seller.get("vat_id") and not seller.get("tax_number"):
        issues.append("missing_tax_id")
    totals = [decimal(fields.get(key)) for key in ("net_total", "tax_total", "gross_total")]
    if any(value is None for value in totals):
        issues.append("missing_amounts")
    if not fields.get("tax_rates"):
        issues.append("missing_tax_rate")
    return issues


def tax_rates(fields: dict[str, Any]) -> list[str]:
    """Unusual rates, and the tax of an invoice with several rates: the lines give the expected
    tax. It is rounded per rate, as on the invoice, so each taxed rate may differ by a cent."""
    lines = [
        (decimal(line.get("net")), decimal(line.get("tax_rate")))
        for line in fields.get("lines") or ()
    ]
    named = {decimal(rate) for rate in fields.get("tax_rates") or ()}
    named |= {rate for _, rate in lines if rate is not None}
    issues = [] if named <= USUAL_TAX_RATES else ["unusual_tax_rate"]
    if len(named) <= 1:
        return issues
    nets: dict[Decimal, Decimal] = {}
    for net, rate in lines:
        if net is None or rate is None:
            return [*issues, "tax_not_verifiable"]
        nets[rate] = nets.get(rate, Decimal(0)) + net
    if nets.keys() != named:
        # No lines, or a rate of the invoice that is on no line.
        return [*issues, "tax_not_verifiable"]
    tax = decimal(fields.get("tax_total"))
    expected = sum((net * rate / 100).quantize(CENT) for rate, net in nets.items())
    taxed = sum(1 for rate in nets if rate)
    if tax is not None and abs(expected - tax) > CENT * taxed:
        issues.append("tax_mismatch")
    return issues


def line_amounts(fields: dict[str, Any]) -> list[str]:
    """Quantity times unit price is the net amount of a line, where all three are known. The
    fields hold neither the base quantity of a price ("per 100") nor a discount of the line: a
    person looks at such a line, because a booking sends quantity and unit price."""
    for line in fields.get("lines") or ():
        quantity, price = decimal(line.get("quantity")), decimal(line.get("unit_price"))
        net = decimal(line.get("net"))
        if quantity is None or price is None or net is None:
            continue
        if abs(quantity * price - net) > CENT:
            return ["line_mismatch"]
    return []


def arithmetic(fields: dict[str, Any]) -> list[str]:
    net, tax, gross = (decimal(fields.get(k)) for k in ("net_total", "tax_total", "gross_total"))
    issues = []
    totals = [value for value in (net, tax, gross) if value is not None]
    if any(value != value.quantize(CENT) for value in totals):
        issues.append("invalid_amounts")
    if net is not None and tax is not None and gross is not None and abs(net + tax - gross) > CENT:
        issues.append("sum_mismatch")
    # "19" and "19.00" are one rate.
    rates = list({decimal(rate) for rate in fields.get("tax_rates") or ()})
    if net is not None and tax is not None and len(rates) == 1 and rates[0] is not None:
        expected = (net * rates[0] / 100).quantize(CENT)
        if abs(expected - tax) > CENT:
            issues.append("tax_mismatch")
    issues += [code for code in tax_rates(fields) if code not in issues]
    line_nets = [decimal(line.get("net")) for line in fields.get("lines") or ()]
    known = [value for value in line_nets if value is not None]
    if (
        net is not None
        and line_nets
        and len(known) == len(line_nets)
        and abs(sum(known) - net) > CENT
    ):
        issues.append("lines_mismatch")
    return issues + line_amounts(fields)


def order_issues(
    fields: dict[str, Any], supplier: Supplier | None, order: Order | None, tolerance: Decimal
) -> list[str]:
    if not fields.get("order_reference"):
        return ["missing_order"]
    if order is None:
        return ["unknown_order"]
    issues = []
    if supplier is not None and not same_supplier(order, supplier):
        issues.append("order_other_supplier")
    if order.status not in ORDER_STATES:
        issues.append("order_closed")
    net = decimal(fields.get("net_total"))
    if order.total is None or order.total <= 0:
        issues.append("order_without_total")
    elif net is not None and abs(net - order.total) / order.total * 100 > tolerance:
        issues.append("amount_differs")
    return issues


def order_exceeded(net: Decimal, others: Decimal, total: Decimal, tolerance: Decimal) -> bool:
    """`others`: the net totals of the other invoices for the same order. Without any, the
    comparison of the invoice alone counts (`amount_differs`)."""
    return bool(others) and (net + others - total) / total * 100 > tolerance


def booking_key(supplier_id: str, number: Any) -> str:
    """Supplier and number: the same for the same invoice, whatever the file."""
    return f"{supplier_id}:{str(number).casefold()}"


def due_date(fields: dict[str, Any], payment_days: int) -> date | None:
    """The due date of the invoice; without one, the payment term from the issue date."""
    due = day(fields.get("due_date"))
    issued = day(fields.get("issue_date"))
    if due is None and issued is not None:
        due = issued + timedelta(days=payment_days)
    return due


def booking_lines(fields: dict[str, Any]) -> list[dict[str, str]]:
    """The lines to book. If one cannot be booked as it is (a fraction, a missing value), the
    invoice is booked as one line with its net total."""
    lines: list[dict[str, str]] = []
    for line in fields.get("lines") or ():
        quantity, price = decimal(line.get("quantity")), decimal(line.get("unit_price"))
        rate, text = decimal(line.get("tax_rate")), line.get("description")
        if quantity is None or price is None or rate is None or not text:
            break
        if quantity != quantity.to_integral() or quantity < 0:
            break
        lines.append(
            {
                "description": str(text)[:200],
                "quantity": str(int(quantity)),
                "unit_price": str(price.quantize(CENT)),
                "tax_rate": str(rate.quantize(CENT)),
            }
        )
    else:
        if lines:
            return lines
    net = decimal(fields.get("net_total")) or Decimal(0)
    rates = fields.get("tax_rates") or ["0"]
    return [
        {
            "description": f"Rechnung {fields.get('number') or ''}".strip()[:200],
            "quantity": "1",
            "unit_price": str(net.quantize(CENT)),
            "tax_rate": str((decimal(rates[0]) or Decimal(0)).quantize(CENT)),
        }
    ]


def query_text(fields: dict[str, Any], issues: list[str]) -> tuple[str, str]:
    """Subject and text of a query to the supplier: a fixed template, no model."""
    number = fields.get("number") or "ohne Nummer"
    issued = day(fields.get("issue_date"))
    dated = f" vom {issued:%d.%m.%Y}" if issued else ""
    points = "\n".join(f"- {ISSUE_TEXTS.get(code, REJECTED_TEXT)}" for code in issues)
    subject = f"Rückfrage zu Ihrer Rechnung {number}"[:300]
    text = (
        "Sehr geehrte Damen und Herren,\n\n"
        f"zu Ihrer Rechnung {number}{dated} haben wir eine Rückfrage:\n\n{points}\n\n"
        "Bitte prüfen Sie die Angaben und senden Sie uns bei Bedarf eine korrigierte Rechnung.\n\n"
        "Mit freundlichen Grüßen\nBuchhaltung"
    )
    return subject, text
