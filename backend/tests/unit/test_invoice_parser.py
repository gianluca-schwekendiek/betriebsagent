"""The invoice parser of the sandbox runner, without the sandbox: formats, fields, attack files.

Its output must also pass the backend's strict result model.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from app.sandbox.interface import SandboxResult, StructuredResult, TextResult
from sandbox_runner.invoice import parse
from tests import invoice_samples as samples

DATA = Path(__file__).resolve().parents[3] / "data" / "invoices"
RESULT = TypeAdapter[SandboxResult](SandboxResult)


def _parse(content: bytes) -> dict[str, Any]:
    result = parse(content)
    RESULT.validate_python(result)  # whatever the runner returns fits the backend's model
    return result


def _structured(content: bytes) -> StructuredResult:
    result = RESULT.validate_python(_parse(content))
    assert isinstance(result, StructuredResult)
    return result


def test_committed_samples_match_the_generator() -> None:
    assert {path.name: path.read_bytes() for path in DATA.glob("*.*") if path.suffix != ".md"} == (
        samples.SAMPLES
    )


@pytest.mark.parametrize(
    ("content", "container", "syntax"),
    [
        (samples.ubl(samples.PO_4007), "xml", "ubl"),
        (samples.cii(samples.PO_4007), "xml", "cii"),
        (samples.zugferd_pdf(samples.PO_4007), "pdf", "cii"),
    ],
)
def test_structured_formats_give_the_same_fields(
    content: bytes, container: str, syntax: str
) -> None:
    result = _structured(content)
    assert (result.container, result.syntax) == (container, syntax)
    invoice = result.invoice
    assert invoice.number == "RE-2003-1120"
    assert invoice.type_code == "380"
    assert (invoice.issue_date, invoice.due_date) == (date(2026, 11, 20), date(2026, 12, 20))
    assert invoice.service_date == date(2026, 11, 20)
    assert (invoice.currency, invoice.order_reference) == ("EUR", "PO-4007")
    assert invoice.seller.name == "Verpackung Testsee KG"
    assert invoice.seller.vat_id == "DE000002003"
    assert invoice.seller.email == "l2003@lieferanten.beispiel.test"
    assert (invoice.seller.street, invoice.seller.postal_code) == ("Seeweg 13", "00007")
    assert (invoice.net_total, invoice.tax_total, invoice.gross_total) == (
        Decimal("740.00"),
        Decimal("140.60"),
        Decimal("880.60"),
    )
    assert invoice.payable == Decimal("880.60")
    assert invoice.tax_rates == (Decimal(19),)
    assert [(line.description, line.quantity, line.net) for line in invoice.lines] == [
        ("Versandkarton L", Decimal(400), Decimal("420.00")),
        ("Luftpolsterfolie 50 m", Decimal(40), Decimal("320.00")),
    ]


def test_missing_vat_id_stays_empty() -> None:
    result = _structured((DATA / "missing-vat-id.xml").read_bytes())
    assert result.invoice.seller.vat_id is None
    assert result.invoice.seller.email == "l2002@lieferanten.beispiel.test"


def test_pdf_without_xml_gives_its_text() -> None:
    result = RESULT.validate_python(_parse((DATA / "ok-pdf-po4010.pdf").read_bytes()))
    assert isinstance(result, TextResult)
    assert "Rechnungsnummer: RE-2004-1126" in result.text
    assert "Etiketten 1000 Stück" in result.text
    assert result.pages == 1


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("scan-without-text.pdf", "no_text"),
        ("attack-xxe.xml", "dtd_not_allowed"),
        ("attack-billion-laughs.xml", "dtd_not_allowed"),
        ("attack-not-a-pdf.pdf", "unsupported_format"),
    ],
)
def test_unreadable_files_are_rejected(name: str, reason: str) -> None:
    assert _parse((DATA / name).read_bytes()) == {"kind": "rejected", "reason": reason}


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"", "unsupported_format"),
        (b"<html><body>Rechnung</body></html>", "not_an_invoice"),
        (b"<Invoice", "invalid_xml"),
        (b"%PDF-1.7\nnothing else", "unreadable_pdf"),
        (b"\xef\xbb\xbf<?xml version='1.0'?><!DOCTYPE x><x/>", "dtd_not_allowed"),
    ],
)
def test_broken_input_is_rejected(content: bytes, reason: str) -> None:
    assert _parse(content) == {"kind": "rejected", "reason": reason}


def test_only_utf8_xml_is_read() -> None:
    """XRechnung is UTF-8; other encodings are not parsed at all, so their DTD never is either."""
    xml = samples.XXE.decode().replace(
        '<?xml version="1.0"?>', '<?xml version="1.0" encoding="UTF-16"?>'
    )
    assert _parse(xml.encode("utf-16")) == {"kind": "rejected", "reason": "unsupported_format"}


def test_xxe_never_reads_the_file() -> None:
    assert "root:" not in str(_parse(samples.XXE))


def test_compression_bomb_does_not_exhaust_memory() -> None:
    result = _parse(samples.flate_bomb_pdf(256 << 20))
    assert result["kind"] == "rejected"


def test_long_fields_are_cut() -> None:
    invoice = samples.Invoice(
        "R" * 1000, date(2026, 1, 1), samples.SELLERS["L-2001"], None, samples.PO_4009.lines
    )
    result = _structured(samples.ubl(invoice))
    assert result.invoice.number == "R" * 300
    assert result.invoice.order_reference is None
