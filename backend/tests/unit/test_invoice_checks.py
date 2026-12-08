"""Checks of incoming invoices and the formats of the invoice actions (no database)."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.approvals.actions import (
    ActionPolicy,
    InvalidAccountsError,
    InvalidActionError,
    parse_account_refs,
    parse_accounts,
    validate_action,
)
from app.core.settings import Settings
from app.workflows import invoice_checks as checks
from sandbox_runner.invoice import parse
from tests import invoice_samples as samples

TOLERANCE = Decimal(2)
SUPPLIER = checks.Supplier(id="L-2003", name="Verpackung Testsee KG", default_account="6800")
ORDER = checks.Order(id="PO-4007", supplier_id="L-2003", status="open", total=Decimal("740.00"))


def _fields(invoice: samples.Invoice = samples.PO_4007) -> dict[str, Any]:
    result = parse(samples.ubl(invoice))
    fields: dict[str, Any] = result["invoice"]
    return fields


def test_a_correct_invoice_has_no_findings() -> None:
    fields = _fields()
    assert checks.gate(fields) is None
    assert checks.required_fields(fields) == []
    assert checks.arithmetic(fields) == []
    assert checks.order_issues(fields, SUPPLIER, ORDER, TOLERANCE) == []


@pytest.mark.parametrize(
    ("change", "issue"),
    [
        ({"number": None}, "missing_number"),
        ({"issue_date": None}, "missing_issue_date"),
        ({"service_date": "31.12.2026"}, "missing_service_date"),
        ({"tax_rates": []}, "missing_tax_rate"),
        ({"net_total": None}, "missing_amounts"),
    ],
)
def test_missing_required_fields(change: dict[str, Any], issue: str) -> None:
    assert issue in checks.required_fields(_fields() | change)


def test_seller_needs_a_name_an_address_and_a_tax_id() -> None:
    fields = _fields()
    seller = fields["seller"] | {"vat_id": None, "tax_number": None, "street": None, "city": None}
    found = checks.required_fields(fields | {"seller": seller})
    assert {"missing_seller", "missing_tax_id"} <= set(found)
    assert "missing_tax_id" not in checks.required_fields(
        fields | {"seller": fields["seller"] | {"vat_id": None, "tax_number": "12/345/67890"}}
    )


def test_arithmetic() -> None:
    fields = _fields()
    assert checks.arithmetic(fields | {"gross_total": "880.61"}) == []  # within one cent
    assert checks.arithmetic(fields | {"gross_total": "881.00"}) == ["sum_mismatch"]
    assert "tax_mismatch" in checks.arithmetic(fields | {"tax_total": "100.00"})
    assert "lines_mismatch" in checks.arithmetic(fields | {"net_total": "700.00"})


def test_order_tolerance_is_two_percent() -> None:
    fields = _fields()
    inside = fields | {"net_total": "754.80"}  # +2.0 %
    outside = fields | {"net_total": "755.00"}
    assert checks.order_issues(inside, SUPPLIER, ORDER, TOLERANCE) == []
    assert checks.order_issues(outside, SUPPLIER, ORDER, TOLERANCE) == ["amount_differs"]


def test_order_findings() -> None:
    fields = _fields()
    other = checks.Order(id="PO-4007", supplier_id="L-2001", status="paid", total=Decimal(740))
    assert checks.order_issues(fields | {"order_reference": None}, SUPPLIER, None, TOLERANCE) == [
        "missing_order"
    ]
    assert checks.order_issues(fields, SUPPLIER, None, TOLERANCE) == ["unknown_order"]
    assert checks.order_issues(fields, SUPPLIER, other, TOLERANCE) == [
        "order_other_supplier",
        "order_closed",
    ]


def test_credit_notes_and_other_currencies_go_to_a_person() -> None:
    assert checks.gate(_fields() | {"type_code": "381"}) == "not_an_invoice_type"
    assert checks.gate(_fields() | {"currency": "USD"}) == "foreign_currency"


def test_due_date_falls_back_to_the_payment_term() -> None:
    fields = _fields()
    assert checks.due_date(fields, 30) == date(2026, 12, 20)
    assert checks.due_date(fields | {"due_date": None}, 14) == date(2026, 12, 4)


def test_booking_lines_and_their_fallback() -> None:
    assert checks.booking_lines(_fields()) == [
        {
            "description": "Versandkarton L",
            "quantity": "400",
            "unit_price": "1.05",
            "tax_rate": "19.00",
        },
        {
            "description": "Luftpolsterfolie 50 m",
            "quantity": "40",
            "unit_price": "8.00",
            "tax_rate": "19.00",
        },
    ]
    half = _fields() | {
        "lines": [
            {
                "description": "Stunden",
                "quantity": "1.5",
                "unit_price": "80",
                "net": "120",
                "tax_rate": "19",
            }
        ]
    }
    assert checks.booking_lines(half) == [
        {
            "description": "Rechnung RE-2003-1120",
            "quantity": "1",
            "unit_price": "740.00",
            "tax_rate": "19.00",
        }
    ]


def test_query_text_lists_every_finding() -> None:
    subject, text = checks.query_text(_fields(), ["duplicate", "amount_differs"])
    assert subject == "Rückfrage zu Ihrer Rechnung RE-2003-1120"
    assert "vom 20.11.2026" in text
    assert f"- {checks.ISSUE_TEXTS['duplicate']}" in text
    assert f"- {checks.ISSUE_TEXTS['amount_differs']}" in text
    _subject, rejected = checks.query_text(_fields(), ["rejected"])
    assert checks.REJECTED_TEXT in rejected


# ----- action formats ------------------------------------------------------------------

POLICY = ActionPolicy.from_settings(Settings())
BOOKING: dict[str, Any] = {
    "invoice_id": "00000000-0000-4000-8000-000000000001",
    "supplier_id": "L-2003",
    "supplier_name": "Verpackung Testsee KG",
    "invoice_number": "RE-2003-1120",
    "invoice_date": "2026-11-20",
    "due_date": "2026-12-20",
    "order_reference": "PO-4007",
    "currency": "EUR",
    "net_total": "740.00",
    "tax_total": "140.60",
    "gross_total": "880.60",
    "account": "6800",
    "account_name": "Porto und Versand",
    "lines": [
        {
            "description": "Versandkarton L",
            "quantity": "400",
            "unit_price": "1.05",
            "tax_rate": "19.00",
        }
    ],
    "file_name": "rechnung.xml",
    "file_sha256": "a" * 64,
}


def _book(args: dict[str, Any], system: str = "mock-accounting") -> object:
    return validate_action("book_invoice", 1, system, "finance", args, policy=POLICY)


def test_a_booking_is_valid() -> None:
    _book(BOOKING)
    assert POLICY.system_for("book_invoice") == "mock-accounting"
    assert POLICY.system_for("draft_query") == "mock-mail"
    assert POLICY.system_for("create_ticket") == "mock-tickets"


@pytest.mark.parametrize(
    "change",
    [
        {"account": "4711"},
        {"account_name": "Bürobedarf"},
        {"net_total": "740"},
        {"net_total": 740},
        {"currency": "USD"},
        {"file_sha256": "x"},
        {"lines": [BOOKING["lines"][0] | {"quantity": "1.5"}]},
        {"supplier_name": "a\x00b"},
        {"extra": "x"},
    ],
)
def test_invalid_bookings_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(InvalidActionError):
        _book(BOOKING | change)


def test_invoice_actions_only_write_to_their_system_and_area() -> None:
    with pytest.raises(InvalidActionError):
        _book(BOOKING, system="mock-tickets")
    with pytest.raises(InvalidActionError):
        validate_action("book_invoice", 1, "mock-accounting", "support", BOOKING, policy=POLICY)


def test_accounts_from_the_settings() -> None:
    assert parse_accounts("4930 = Bürobedarf, 4910=Porto") == {
        "4930": "Bürobedarf",
        "4910": "Porto",
    }
    assert ActionPolicy.from_settings(Settings(invoice_accounts="")).invoice_accounts == {
        "6815": "Bürobedarf",
        "6800": "Porto und Versand",
    }
    for value in ("4930", "x=Name", "4930=Bürobedarf,4930=Porto", "4930=<b>"):
        with pytest.raises(InvalidAccountsError):
            parse_accounts(value)


# ----- systems of each kind (decision 0055) -------------------------------------------

LEXWARE = ActionPolicy.from_settings(
    Settings(accounting_system="lexware", invoice_accounts_lexware="6800=cat-porto")
)


def test_the_order_supplier_is_compared_by_its_vat_id_where_the_system_names_it() -> None:
    supplier = checks.Supplier(id="L-2003", name="x", default_account=None, vat_id="DE000002003")
    by_vat = checks.Order(
        id="PO-1",
        supplier_id="Verpackung",
        status="open",
        total=None,
        supplier_vat_id="de 0000 02003",
    )
    assert checks.same_supplier(by_vat, supplier)
    other = checks.Order(
        id="PO-1", supplier_id="L-2003", status="open", total=None, supplier_vat_id="DE000002001"
    )
    assert not checks.same_supplier(other, supplier)
    # A supplier without VAT ID never matches an order that names one.
    without = checks.Supplier(id="L-2003", name="x", default_account=None)
    assert not checks.same_supplier(by_vat, without)
    # Without a VAT ID on the order, the IDs count, as with the mocks.
    assert checks.same_supplier(ORDER, SUPPLIER)


def test_bookings_and_drafts_go_to_the_configured_systems() -> None:
    assert LEXWARE.system_for("book_invoice") == "lexware"
    assert LEXWARE.system_for("draft_query") == "mock-mail"
    gmail = ActionPolicy.from_settings(Settings(mail_system="gmail"))
    assert gmail.system_for("draft_query") == "gmail"
    # A new proposal only to the configured system.
    with pytest.raises(InvalidActionError, match="system"):
        validate_action("book_invoice", 1, "mock-accounting", "finance", BOOKING, policy=LEXWARE)
    with pytest.raises(InvalidActionError, match="system"):
        _book(BOOKING, system="lexware")


def test_lexware_books_only_accounts_with_a_category() -> None:
    validate_action("book_invoice", 1, "lexware", "finance", BOOKING, policy=LEXWARE)
    # Its contacts are UUIDs (decision 0055).
    lexware = BOOKING | {"supplier_id": "3637de31-7561-5fe2-998a-b9b279309108"}
    validate_action("book_invoice", 1, "lexware", "finance", lexware, policy=LEXWARE)
    assert LEXWARE.account_ref("lexware", "6800") == "cat-porto"
    assert LEXWARE.account_ref("lexware", "6815") is None
    # The mock books on the number itself.
    assert LEXWARE.account_ref("mock-accounting", "6815") == "6815"
    unmapped = BOOKING | {"account": "6815", "account_name": "Bürobedarf"}
    with pytest.raises(InvalidActionError, match="account"):
        validate_action("book_invoice", 1, "lexware", "finance", unmapped, policy=LEXWARE)


def test_categories_from_the_settings() -> None:
    assert parse_account_refs(" 6815 = 3a7c-b2 , 6800=cat_2", "lexware") == {
        "6815": "3a7c-b2",
        "6800": "cat_2",
    }
    assert parse_account_refs("", "lexware") == {}
    for value in ("6815", "x=cat", "6815=a,6815=b", "6815=<b>", "6815=" + "a" * 65):
        with pytest.raises(InvalidAccountsError, match="INVOICE_ACCOUNTS_LEXWARE"):
            parse_account_refs(value, "lexware")
    # A wrong list stops the start of the API, as for the other lists.
    with pytest.raises(InvalidAccountsError):
        ActionPolicy.from_settings(Settings(invoice_accounts_lexware="6815"))
