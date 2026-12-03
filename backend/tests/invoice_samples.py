"""Fictitious test invoices: XRechnung (UBL and CII), ZUGFeRD, plain PDF and attack files.

Only the standard library and pypdf. `docker compose run --rm dev invoice-files` writes `SAMPLES`
to data/invoices; tests build variants with their own numbers. The XML follows the structure of
XRechnung 3.0 for the fields the workflow reads; it is not validated against the official schemas.
"""

import io
import zlib
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Final
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter

CENT: Final = Decimal("0.01")
XRECHNUNG: Final = "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
UBL_NS: Final = (
    'xmlns:ubl="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" '
    'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
    'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"'
)
CII_NS: Final = (
    'xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" '
    'xmlns:ram="urn:un:unece:uncefact:data:standard:'
    'ReusableAggregateBusinessInformationEntity:100" '
    'xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"'
)


@dataclass(frozen=True)
class Seller:
    name: str
    street: str
    postal_code: str
    city: str
    vat_id: str | None
    email: str


@dataclass(frozen=True)
class Line:
    name: str
    quantity: int
    price: Decimal
    tax_rate: Decimal = Decimal(19)

    @property
    def net(self) -> Decimal:
        return (self.quantity * self.price).quantize(CENT)


@dataclass(frozen=True)
class Invoice:
    number: str
    issue_date: date
    seller: Seller
    order: str | None
    lines: tuple[Line, ...]
    currency: str = "EUR"
    type_code: str = "380"

    @property
    def due_date(self) -> date:
        return self.issue_date + timedelta(days=30)

    @property
    def net(self) -> Decimal:
        return sum((line.net for line in self.lines), Decimal(0))

    @property
    def tax(self) -> Decimal:
        rate = self.lines[0].tax_rate
        return (self.net * rate / 100).quantize(CENT)

    @property
    def gross(self) -> Decimal:
        return self.net + self.tax


SELLERS: Final = {
    "L-2001": Seller(
        "Papierwerk Musterwald GmbH",
        "Waldstraße 11",
        "00006",
        "Beispieltal",
        "DE000002001",
        "l2001@lieferanten.beispiel.test",
    ),
    "L-2002": Seller(
        "Bürotechnik Probehain GmbH",
        "Hainweg 12",
        "00006",
        "Beispieltal",
        "DE000002002",
        "l2002@lieferanten.beispiel.test",
    ),
    "L-2003": Seller(
        "Verpackung Testsee KG",
        "Seeweg 13",
        "00007",
        "Testsee",
        "DE000002003",
        "l2003@lieferanten.beispiel.test",
    ),
    "L-2004": Seller(
        "Druckhaus Mustertal GmbH",
        "Talstraße 14",
        "00007",
        "Testsee",
        "DE000002004",
        "l2004@lieferanten.beispiel.test",
    ),
}

# One invoice per open purchase order of the seed data (PO-4007 to PO-4010).
PO_4007: Final = Invoice(
    "RE-2003-1120",
    date(2026, 11, 20),
    SELLERS["L-2003"],
    "PO-4007",
    (Line("Versandkarton L", 400, Decimal("1.05")), Line("Luftpolsterfolie 50 m", 40, Decimal(8))),
)
PO_4008: Final = Invoice(
    "RE-2002-1121",
    date(2026, 11, 21),
    SELLERS["L-2002"],
    "PO-4008",
    (Line("Toner farbig T100C", 10, Decimal(52)),),
)
PO_4009: Final = Invoice(
    "RE-2001-1125",
    date(2026, 11, 25),
    SELLERS["L-2001"],
    "PO-4009",
    (Line("Kopierpapier A4 500 Blatt", 200, Decimal("3.10")),),
)
PO_4010: Final = Invoice(
    "RE-2004-1126",
    date(2026, 11, 26),
    SELLERS["L-2004"],
    "PO-4010",
    (Line("Etiketten 1000 Stück", 20, Decimal("6.50")),),
)
# Same supplier and number as the booked document D-6006.
DUPLICATE: Final = Invoice(
    "RE-2001-1023",
    date(2026, 10, 23),
    SELLERS["L-2001"],
    "PO-4006",
    (Line("Kopierpapier A4 500 Blatt", 100, Decimal("3.10")),),
)


def _money(value: Decimal) -> str:
    return f"{value.quantize(CENT)}"


def _de(value: Decimal) -> str:
    return f"{value.quantize(CENT):,}".replace(",", "X").replace(".", ",").replace("X", ".")


def ubl(invoice: Invoice) -> bytes:
    s, cur = invoice.seller, invoice.currency
    rate = invoice.lines[0].tax_rate
    vat = (
        f"<cac:PartyTaxScheme><cbc:CompanyID>{s.vat_id}</cbc:CompanyID>"
        "<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>"
        if s.vat_id
        else ""
    )
    order = (
        f"<cac:OrderReference><cbc:ID>{escape(invoice.order)}</cbc:ID></cac:OrderReference>"
        if invoice.order
        else ""
    )
    lines = "".join(
        f"<cac:InvoiceLine><cbc:ID>{i}</cbc:ID>"
        f'<cbc:InvoicedQuantity unitCode="C62">{line.quantity}</cbc:InvoicedQuantity>'
        f'<cbc:LineExtensionAmount currencyID="{cur}">{_money(line.net)}</cbc:LineExtensionAmount>'
        f"<cac:Item><cbc:Name>{escape(line.name)}</cbc:Name><cac:ClassifiedTaxCategory>"
        f"<cbc:ID>S</cbc:ID><cbc:Percent>{line.tax_rate}</cbc:Percent>"
        "<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:ClassifiedTaxCategory></cac:Item>"
        f'<cac:Price><cbc:PriceAmount currencyID="{cur}">{_money(line.price)}</cbc:PriceAmount>'
        "</cac:Price></cac:InvoiceLine>"
        for i, line in enumerate(invoice.lines, start=1)
    )
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<ubl:Invoice {UBL_NS}>'
        f"<cbc:CustomizationID>{XRECHNUNG}</cbc:CustomizationID>"
        f"<cbc:ID>{escape(invoice.number)}</cbc:ID>"
        f"<cbc:IssueDate>{invoice.issue_date.isoformat()}</cbc:IssueDate>"
        f"<cbc:DueDate>{invoice.due_date.isoformat()}</cbc:DueDate>"
        f"<cbc:InvoiceTypeCode>{invoice.type_code}</cbc:InvoiceTypeCode>"
        f"<cbc:DocumentCurrencyCode>{cur}</cbc:DocumentCurrencyCode>"
        "<cbc:BuyerReference>BEISPIEL-EINKAUF</cbc:BuyerReference>"
        f"{order}"
        "<cac:AccountingSupplierParty><cac:Party>"
        f'<cbc:EndpointID schemeID="EM">{s.email}</cbc:EndpointID>'
        f"<cac:PostalAddress><cbc:StreetName>{escape(s.street)}</cbc:StreetName>"
        f"<cbc:CityName>{escape(s.city)}</cbc:CityName><cbc:PostalZone>{s.postal_code}</cbc:PostalZone>"
        "<cac:Country><cbc:IdentificationCode>DE</cbc:IdentificationCode></cac:Country>"
        f"</cac:PostalAddress>{vat}"
        f"<cac:PartyLegalEntity><cbc:RegistrationName>{escape(s.name)}</cbc:RegistrationName>"
        "</cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>"
        "<cac:AccountingCustomerParty><cac:Party><cac:PartyLegalEntity>"
        "<cbc:RegistrationName>Beispiel GmbH</cbc:RegistrationName>"
        "</cac:PartyLegalEntity></cac:Party></cac:AccountingCustomerParty>"
        f"<cac:Delivery><cbc:ActualDeliveryDate>{invoice.issue_date.isoformat()}"
        "</cbc:ActualDeliveryDate></cac:Delivery>"
        f'<cac:TaxTotal><cbc:TaxAmount currencyID="{cur}">{_money(invoice.tax)}</cbc:TaxAmount>'
        f'<cac:TaxSubtotal><cbc:TaxableAmount currencyID="{cur}">{_money(invoice.net)}'
        f'</cbc:TaxableAmount><cbc:TaxAmount currencyID="{cur}">{_money(invoice.tax)}'
        "</cbc:TaxAmount>"
        f"<cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>{rate}</cbc:Percent>"
        "<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal>"
        "</cac:TaxTotal><cac:LegalMonetaryTotal>"
        f'<cbc:LineExtensionAmount currencyID="{cur}">{_money(invoice.net)}'
        "</cbc:LineExtensionAmount>"
        f'<cbc:TaxExclusiveAmount currencyID="{cur}">{_money(invoice.net)}</cbc:TaxExclusiveAmount>'
        f'<cbc:TaxInclusiveAmount currencyID="{cur}">{_money(invoice.gross)}'
        "</cbc:TaxInclusiveAmount>"
        f'<cbc:PayableAmount currencyID="{cur}">{_money(invoice.gross)}</cbc:PayableAmount>'
        f"</cac:LegalMonetaryTotal>{lines}</ubl:Invoice>\n"
    )
    return xml.encode()


def _cii_date(value: date) -> str:
    return f'<udt:DateTimeString format="102">{value.strftime("%Y%m%d")}</udt:DateTimeString>'


def cii(invoice: Invoice) -> bytes:
    s, cur = invoice.seller, invoice.currency
    rate = invoice.lines[0].tax_rate
    vat = (
        f'<ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">{s.vat_id}</ram:ID>'
        "</ram:SpecifiedTaxRegistration>"
        if s.vat_id
        else ""
    )
    order = (
        "<ram:BuyerOrderReferencedDocument>"
        f"<ram:IssuerAssignedID>{escape(invoice.order)}</ram:IssuerAssignedID>"
        "</ram:BuyerOrderReferencedDocument>"
        if invoice.order
        else ""
    )
    lines = "".join(
        "<ram:IncludedSupplyChainTradeLineItem>"
        f"<ram:AssociatedDocumentLineDocument><ram:LineID>{i}</ram:LineID>"
        "</ram:AssociatedDocumentLineDocument>"
        f"<ram:SpecifiedTradeProduct><ram:Name>{escape(line.name)}</ram:Name></ram:SpecifiedTradeProduct>"
        "<ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice>"
        f"<ram:ChargeAmount>{_money(line.price)}</ram:ChargeAmount>"
        "</ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement>"
        "<ram:SpecifiedLineTradeDelivery>"
        f'<ram:BilledQuantity unitCode="C62">{line.quantity}</ram:BilledQuantity>'
        "</ram:SpecifiedLineTradeDelivery><ram:SpecifiedLineTradeSettlement>"
        "<ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:CategoryCode>S</ram:CategoryCode>"
        f"<ram:RateApplicablePercent>{line.tax_rate}</ram:RateApplicablePercent></ram:ApplicableTradeTax>"
        "<ram:SpecifiedTradeSettlementLineMonetarySummation>"
        f"<ram:LineTotalAmount>{_money(line.net)}</ram:LineTotalAmount>"
        "</ram:SpecifiedTradeSettlementLineMonetarySummation></ram:SpecifiedLineTradeSettlement>"
        "</ram:IncludedSupplyChainTradeLineItem>"
        for i, line in enumerate(invoice.lines, start=1)
    )
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<rsm:CrossIndustryInvoice {CII_NS}>'
        "<rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter>"
        f"<ram:ID>{XRECHNUNG}</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter>"
        "</rsm:ExchangedDocumentContext><rsm:ExchangedDocument>"
        f"<ram:ID>{escape(invoice.number)}</ram:ID><ram:TypeCode>{invoice.type_code}</ram:TypeCode>"
        f"<ram:IssueDateTime>{_cii_date(invoice.issue_date)}</ram:IssueDateTime>"
        f"</rsm:ExchangedDocument><rsm:SupplyChainTradeTransaction>{lines}"
        "<ram:ApplicableHeaderTradeAgreement><ram:BuyerReference>BEISPIEL-EINKAUF</ram:BuyerReference>"
        f"<ram:SellerTradeParty><ram:Name>{escape(s.name)}</ram:Name>"
        f"<ram:PostalTradeAddress><ram:PostcodeCode>{s.postal_code}</ram:PostcodeCode>"
        f"<ram:LineOne>{escape(s.street)}</ram:LineOne><ram:CityName>{escape(s.city)}</ram:CityName>"
        "<ram:CountryID>DE</ram:CountryID></ram:PostalTradeAddress>"
        f'<ram:URIUniversalCommunication><ram:URIID schemeID="EM">{s.email}</ram:URIID>'
        f"</ram:URIUniversalCommunication>{vat}</ram:SellerTradeParty>"
        "<ram:BuyerTradeParty><ram:Name>Beispiel GmbH</ram:Name></ram:BuyerTradeParty>"
        f"{order}</ram:ApplicableHeaderTradeAgreement>"
        "<ram:ApplicableHeaderTradeDelivery><ram:ActualDeliverySupplyChainEvent>"
        f"<ram:OccurrenceDateTime>{_cii_date(invoice.issue_date)}</ram:OccurrenceDateTime>"
        "</ram:ActualDeliverySupplyChainEvent></ram:ApplicableHeaderTradeDelivery>"
        f"<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>{cur}</ram:InvoiceCurrencyCode>"
        f"<ram:ApplicableTradeTax><ram:CalculatedAmount>{_money(invoice.tax)}</ram:CalculatedAmount>"
        f"<ram:TypeCode>VAT</ram:TypeCode><ram:BasisAmount>{_money(invoice.net)}</ram:BasisAmount>"
        "<ram:CategoryCode>S</ram:CategoryCode>"
        f"<ram:RateApplicablePercent>{rate}</ram:RateApplicablePercent></ram:ApplicableTradeTax>"
        "<ram:SpecifiedTradePaymentTerms>"
        f"<ram:DueDateDateTime>{_cii_date(invoice.due_date)}</ram:DueDateDateTime>"
        "</ram:SpecifiedTradePaymentTerms><ram:SpecifiedTradeSettlementHeaderMonetarySummation>"
        f"<ram:LineTotalAmount>{_money(invoice.net)}</ram:LineTotalAmount>"
        f"<ram:TaxBasisTotalAmount>{_money(invoice.net)}</ram:TaxBasisTotalAmount>"
        f'<ram:TaxTotalAmount currencyID="{cur}">{_money(invoice.tax)}</ram:TaxTotalAmount>'
        f"<ram:GrandTotalAmount>{_money(invoice.gross)}</ram:GrandTotalAmount>"
        f"<ram:DuePayableAmount>{_money(invoice.gross)}</ram:DuePayableAmount>"
        "</ram:SpecifiedTradeSettlementHeaderMonetarySummation></ram:ApplicableHeaderTradeSettlement>"
        "</rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>\n"
    )
    return xml.encode()


def _pdf(page_texts: list[str], drawing: str = "") -> bytes:
    """A minimal one-page PDF with Helvetica (WinAnsiEncoding), written by hand and reproducible."""

    def literal(text: str) -> str:
        raw = text.encode("cp1252")
        return raw.decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    text = "".join(f"({literal(line)}) '\n" for line in page_texts)
    stream = (f"BT /F1 10 Tf 50 800 Td 14 TL\n{text}ET\n" if page_texts else "") + drawing
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    trailer = f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    out.write(trailer.encode())
    return out.getvalue()


def text_lines(invoice: Invoice) -> list[str]:
    s = invoice.seller
    rate = invoice.lines[0].tax_rate
    lines = [
        "Rechnung",
        f"{s.name}, {s.street}, {s.postal_code} {s.city}",
        f"USt-IdNr.: {s.vat_id}" if s.vat_id else "",
        f"E-Mail: {s.email}",
        f"Rechnungsnummer: {invoice.number}",
        f"Rechnungsdatum: {invoice.issue_date:%d.%m.%Y}",
        f"Leistungsdatum: {invoice.issue_date:%d.%m.%Y}",
        f"Fällig am: {invoice.due_date:%d.%m.%Y}",
        f"Bestellnummer: {invoice.order}" if invoice.order else "",
    ]
    lines += [
        f"Pos. {i}: {line.name}, Menge {line.quantity}, Einzelpreis {_de(line.price)} EUR,"
        f" USt {line.tax_rate} %, Betrag {_de(line.net)} EUR"
        for i, line in enumerate(invoice.lines, start=1)
    ]
    lines += [
        f"Nettobetrag: {_de(invoice.net)} EUR",
        f"Umsatzsteuer {rate} %: {_de(invoice.tax)} EUR",
        f"Gesamtbetrag: {_de(invoice.gross)} EUR",
    ]
    return [line for line in lines if line]


def text_pdf(invoice: Invoice) -> bytes:
    return _pdf(text_lines(invoice))


def zugferd_pdf(invoice: Invoice) -> bytes:
    """A visible PDF with the CII data embedded as factur-x.xml (not PDF/A-3 conformant)."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(text_pdf(invoice))))
    writer.add_attachment("factur-x.xml", cii(invoice))
    writer.add_metadata({"/Producer": "invoice_samples"})
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def scan_pdf() -> bytes:
    """Like a scan: a page with drawings but no text."""
    return _pdf([], "0.8 g 50 600 495 200 re f 0 g 60 700 200 20 re f\n")


XXE: Final = (
    b'<?xml version="1.0"?>\n<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>\n'
    b"<rsm:CrossIndustryInvoice " + CII_NS.encode() + b"><rsm:ExchangedDocument>"
    b"<ram:ID>&x;</ram:ID></rsm:ExchangedDocument></rsm:CrossIndustryInvoice>\n"
)
BILLION_LAUGHS: Final = (
    b'<?xml version="1.0"?>\n<!DOCTYPE lolz [<!ENTITY lol "lol">'
    + b"".join(
        f'<!ENTITY lol{i} "{("&lol" + (str(i - 1) if i > 1 else "") + ";") * 10}">'.encode()
        for i in range(1, 10)
    )
    + b"]>\n<rsm:CrossIndustryInvoice "
    + CII_NS.encode()
    + b"><rsm:ExchangedDocument><ram:ID>&lol9;</ram:ID></rsm:ExchangedDocument>"
    b"</rsm:CrossIndustryInvoice>\n"
)
# PNG signature and header: not a PDF, whatever the file name says.
NOT_A_PDF: Final = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def flate_bomb_pdf(inflated_bytes: int = 1 << 30) -> bytes:
    """A PDF whose page content inflates to `inflated_bytes` (built in tests, not committed)."""
    compressor = zlib.compressobj(9)
    chunk = b" " * (1 << 20)
    data = b"".join(compressor.compress(chunk) for _ in range(inflated_bytes >> 20))
    data += compressor.flush()
    head = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    pages = b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    page = (
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R >>"
        b"\nendobj\n"
    )
    stream = (
        f"4 0 obj\n<< /Length {len(data)} /Filter /FlateDecode >>\nstream\n".encode()
        + data
        + b"\nendstream\nendobj\n"
    )
    return head + pages + page + stream + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"


def with_number(invoice: Invoice, number: str) -> Invoice:
    return replace(invoice, number=number)


SAMPLES: Final[dict[str, bytes]] = {
    "ok-xrechnung-ubl-po4007.xml": ubl(PO_4007),
    "ok-xrechnung-cii-po4008.xml": cii(PO_4008),
    "ok-zugferd-po4009.pdf": zugferd_pdf(PO_4009),
    "ok-pdf-po4010.pdf": text_pdf(PO_4010),
    "duplicate-d6006.xml": ubl(DUPLICATE),
    "missing-vat-id.xml": cii(
        replace(PO_4008, number="RE-2002-1122", seller=replace(SELLERS["L-2002"], vat_id=None))
    ),
    # 440 instead of 400 boxes: 782.00 EUR net against 740.00 EUR ordered (5.7 %).
    "po-mismatch-po4007.xml": ubl(
        replace(
            PO_4007,
            number="RE-2003-1121",
            lines=(Line("Versandkarton L", 440, Decimal("1.05")), PO_4007.lines[1]),
        )
    ),
    "scan-without-text.pdf": scan_pdf(),
    "attack-xxe.xml": XXE,
    "attack-billion-laughs.xml": BILLION_LAUGHS,
    "attack-not-a-pdf.pdf": NOT_A_PDF,
}
