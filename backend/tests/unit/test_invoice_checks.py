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


# ----- tax rates, several rates and line amounts (addendum of 0037, 13.12.2026) ---------------


def _line(quantity: str | None, price: str | None, net: str | None, rate: str | None) -> Any:
    return {
        "description": "Ware",
        "quantity": quantity,
        "unit_price": price,
        "net": net,
        "tax_rate": rate,
    }


def _several_rates(tax: str, *lines: Any, rates: tuple[str, ...] = ("7", "19")) -> dict[str, Any]:
    """An invoice with a 19 % line of 100.00 and a 7 % line of 50.00: 19.00 + 3.50 tax."""
    chosen = lines or (_line("10", "10.00", "100.00", "19"), _line("5", "10.00", "50.00", "7"))
    net = sum((Decimal(line["net"]) for line in chosen if line["net"]), Decimal(0))
    return _fields() | {
        "tax_rates": list(rates),
        "lines": list(chosen),
        "net_total": str(net),
        "tax_total": tax,
        "gross_total": str(net + Decimal(tax)),
    }


@pytest.mark.parametrize("rate", ["0", "0.00", "7", "7.00", "19", "19.00"])
def test_usual_tax_rates_are_no_finding(rate: str) -> None:
    tax = (Decimal(740) * Decimal(rate) / 100).quantize(checks.CENT)
    fields = _fields() | {
        "tax_rates": [rate],
        "tax_total": str(tax),
        "gross_total": str(740 + tax),
    }
    lines = [line | {"tax_rate": rate} for line in fields["lines"]]
    assert checks.arithmetic(fields | {"lines": lines}) == []


@pytest.mark.parametrize("rate", ["5", "16", "19.5", "20", "-19", "0.19"])
def test_any_other_tax_rate_is_a_finding(rate: str) -> None:
    tax = (Decimal(740) * Decimal(rate) / 100).quantize(checks.CENT)
    fields = _fields() | {
        "tax_rates": [rate],
        "tax_total": str(tax),
        "gross_total": str(740 + tax),
    }
    lines = [line | {"tax_rate": rate} for line in fields["lines"]]
    assert checks.arithmetic(fields | {"lines": lines}) == ["unusual_tax_rate"]
    # Also when only a line names it.
    assert "unusual_tax_rate" in checks.arithmetic(_fields() | {"lines": lines})


def test_the_tax_of_several_rates_is_the_sum_over_their_lines() -> None:
    assert checks.arithmetic(_several_rates("22.50")) == []
    assert checks.arithmetic(_several_rates("28.50")) == ["tax_mismatch"]  # 19 % of everything
    assert checks.arithmetic(_several_rates("22.47")) == ["tax_mismatch"]
    with_zero = (*_several_rates("22.50")["lines"], _line("1", "20.00", "20.00", "0"))
    assert checks.arithmetic(_several_rates("22.50", *with_zero, rates=("0", "7", "19"))) == []


def test_the_tax_of_several_rates_may_differ_by_a_cent_per_taxed_rate() -> None:
    # 19 % of 0.50 is 0.095 and 7 % of 0.50 is 0.035: 0.12 to 0.14, however each one is rounded.
    half_cents = (_line("1", "0.50", "0.50", "19"), _line("1", "0.50", "0.50", "7"))
    for tax in ("0.12", "0.13", "0.14"):
        assert checks.arithmetic(_several_rates(tax, *half_cents)) == []
    # A rate of 0 % has nothing to round: one cent for the other rate, no more.
    one_taxed = (_line("1", "100.00", "100.00", "19"), _line("1", "50.00", "50.00", "0"))
    assert checks.arithmetic(_several_rates("19.01", *one_taxed, rates=("0", "19"))) == []
    assert checks.arithmetic(_several_rates("19.02", *one_taxed, rates=("0", "19"))) == [
        "tax_mismatch"
    ]


@pytest.mark.parametrize(
    "lines",
    [
        [],
        [_line("10", "10.00", "100.00", "19"), _line("5", "10.00", "50.00", None)],
        [_line("10", "10.00", "100.00", "19"), _line("5", "10.00", None, "7")],
        [_line("10", "10.00", "100.00", "19"), _line("5", "10.00", "50.00", "19")],
    ],
    ids=["no lines", "line without rate", "line without net amount", "rate on no line"],
)
def test_several_rates_that_the_lines_do_not_explain_are_a_finding(lines: list[Any]) -> None:
    fields = _several_rates("22.50") | {"lines": lines}
    assert checks.arithmetic(fields) == ["tax_not_verifiable"]


def test_rates_named_only_on_the_lines_count_as_well() -> None:
    # The invoice names 19 % for everything, one line 7 %.
    fields = _several_rates("28.50", rates=("19",))
    assert checks.arithmetic(fields) == ["tax_mismatch"]


def test_the_same_rate_written_in_two_ways_is_one_rate() -> None:
    fields = _fields() | {"tax_rates": ["19", "19.00"]}
    assert checks.arithmetic(fields) == []
    wrong = fields | {"tax_total": "100.00", "gross_total": "840.00"}
    assert checks.arithmetic(wrong) == ["tax_mismatch"]


def test_quantity_times_unit_price_is_the_net_amount_of_a_line() -> None:
    fields = _fields()
    first, second = fields["lines"]
    # The sum of the lines is right, the first line is not.
    wrong = fields | {"lines": [first | {"unit_price": "1.50"}, second]}
    assert checks.arithmetic(wrong) == ["line_mismatch"]
    # Rounded to the cent: 3 x 0.3333 = 0.9999, and 7 x 1.005 = 7.035.
    rounded = [_line("3", "0.3333", "1.00", "19"), _line("7", "1.005", "7.04", "19")]
    single = _several_rates("1.53", *rounded, rates=("19",))
    assert checks.arithmetic(single) == []


@pytest.mark.parametrize("missing", ["quantity", "unit_price", "net"])
def test_a_line_is_only_compared_if_all_three_values_are_known(missing: str) -> None:
    fields = _fields()
    first, second = fields["lines"]
    lines = [first | {"unit_price": "1.50"} | {missing: None}, second]
    assert "line_mismatch" not in checks.arithmetic(fields | {"lines": lines})


@pytest.mark.parametrize(
    "content",
    [
        # 400 boxes at 105.00 per 100: the parser reads the price without its base quantity.
        samples.ubl(samples.PO_4007).replace(
            b'<cbc:PriceAmount currencyID="EUR">1.05</cbc:PriceAmount>',
            b'<cbc:PriceAmount currencyID="EUR">105.00</cbc:PriceAmount>'
            b'<cbc:BaseQuantity unitCode="C62">100</cbc:BaseQuantity>',
        ),
        samples.cii(samples.PO_4007).replace(
            b"<ram:ChargeAmount>1.05</ram:ChargeAmount>",
            b"<ram:ChargeAmount>105.00</ram:ChargeAmount>"
            b'<ram:BasisQuantity unitCode="C62">100</ram:BasisQuantity>',
        ),
    ],
    ids=["ubl", "cii"],
)
def test_a_price_per_base_quantity_goes_to_a_person(content: bytes) -> None:
    """The fields hold no base quantity, and a booking sends quantity and unit price."""
    fields: dict[str, Any] = parse(content)["invoice"]
    assert fields["lines"][0]["unit_price"] == "105.00"
    assert checks.arithmetic(fields) == ["line_mismatch"]
    assert "Preisbasis" in checks.ISSUE_TEXTS["line_mismatch"]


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


@pytest.mark.parametrize("total", [None, Decimal(0), Decimal("-740.00")])
def test_an_order_without_a_usable_total_is_a_finding(total: Decimal | None) -> None:
    order = checks.Order(id="PO-4007", supplier_id="L-2003", status="open", total=total)
    assert checks.order_issues(_fields(), SUPPLIER, order, TOLERANCE) == ["order_without_total"]


def test_all_invoices_for_an_order_together_stay_within_its_total() -> None:
    total, net = Decimal("740.00"), Decimal("370.00")
    assert not checks.order_exceeded(net, Decimal(0), total, TOLERANCE)
    assert not checks.order_exceeded(net, Decimal("370.00"), total, TOLERANCE)
    assert not checks.order_exceeded(net, Decimal("384.80"), total, TOLERANCE)  # +2.0 %
    assert checks.order_exceeded(net, Decimal("384.81"), total, TOLERANCE)


def test_every_finding_has_a_text_for_the_query() -> None:
    codes = [
        "unusual_tax_rate",
        "tax_not_verifiable",
        "line_mismatch",
        "order_without_total",
        "order_exceeded",
    ]
    _subject, text = checks.query_text(_fields(), codes)
    assert checks.REJECTED_TEXT not in text
    assert all(f"- {checks.ISSUE_TEXTS[code]}" in text for code in codes)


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
