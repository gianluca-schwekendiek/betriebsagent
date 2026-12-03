"""Reads an invoice file of unknown origin. Runs only inside the sandbox (decision 0036).

XRechnung (UBL or CII) is read from the XML; ZUGFeRD from the XML embedded in the PDF. A PDF
without embedded XML yields only its text. Everything in the file is data, never instructions.
The result is a plain JSON object; the backend validates it again.
"""

import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from lxml import etree
from pypdf import PdfReader

MAX_LINES: Final = 500
MAX_PAGES: Final = 20
MAX_TEXT_CHARS: Final = 20_000
MAX_FIELD_CHARS: Final = 300
EMBEDDED_XML: Final = frozenset({"factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml"})

UBL: Final = {
    "inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cn": "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
CII: Final = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}


class Rejected(Exception):  # noqa: N818 - a result, not a failure of the parser
    """The file is not a readable invoice; `reason` is a short code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _parser() -> etree.XMLParser:
    # No entities, no DTD, no network, no huge documents (XXE and entity expansion).
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
    )


def _text(root: Any, path: str, ns: dict[str, str]) -> str | None:
    found = root.xpath(path, namespaces=ns)
    if not found:
        return None
    node = found[0]
    value = node if isinstance(node, str) else node.text
    if value is None:
        return None
    cleaned = " ".join(str(value).split())
    return cleaned[:MAX_FIELD_CHARS] or None


def _amount(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return str(number) if number.is_finite() else None


def _iso_date(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _cii_date(value: str | None) -> str | None:
    if value is None or not re.fullmatch(r"\d{8}", value):
        return None
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:])).isoformat()
    except ValueError:
        return None


def _ubl(root: Any) -> dict[str, Any]:
    ns = UBL
    party = "/*/cac:AccountingSupplierParty/cac:Party"
    lines = root.xpath("/*/cac:InvoiceLine | /*/cac:CreditNoteLine", namespaces=ns)
    if len(lines) > MAX_LINES:
        raise Rejected("too_many_lines")
    return {
        "number": _text(root, "/*/cbc:ID", ns),
        "type_code": _text(root, "/*/cbc:InvoiceTypeCode | /*/cbc:CreditNoteTypeCode", ns),
        "issue_date": _iso_date(_text(root, "/*/cbc:IssueDate", ns)),
        "due_date": _iso_date(
            _text(root, "/*/cbc:DueDate | /*/cac:PaymentMeans/cbc:PaymentDueDate", ns)
        ),
        "service_date": _iso_date(
            _text(
                root,
                "/*/cac:Delivery/cbc:ActualDeliveryDate | /*/cac:InvoicePeriod/cbc:EndDate",
                ns,
            )
        ),
        "currency": _text(root, "/*/cbc:DocumentCurrencyCode", ns),
        "buyer_reference": _text(root, "/*/cbc:BuyerReference", ns),
        "order_reference": _text(root, "/*/cac:OrderReference/cbc:ID", ns),
        "seller": {
            "name": _text(
                root,
                f"{party}/cac:PartyLegalEntity/cbc:RegistrationName"
                f" | {party}/cac:PartyName/cbc:Name",
                ns,
            ),
            "vat_id": _text(
                root, f"{party}/cac:PartyTaxScheme[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID", ns
            ),
            "tax_number": _text(
                root,
                f"{party}/cac:PartyTaxScheme[not(cac:TaxScheme/cbc:ID='VAT')]/cbc:CompanyID",
                ns,
            ),
            "street": _text(root, f"{party}/cac:PostalAddress/cbc:StreetName", ns),
            "postal_code": _text(root, f"{party}/cac:PostalAddress/cbc:PostalZone", ns),
            "city": _text(root, f"{party}/cac:PostalAddress/cbc:CityName", ns),
            "country": _text(
                root, f"{party}/cac:PostalAddress/cac:Country/cbc:IdentificationCode", ns
            ),
            "email": _text(
                root,
                f"{party}/cbc:EndpointID[@schemeID='EM'] | {party}/cac:Contact/cbc:ElectronicMail",
                ns,
            ),
        },
        "net_total": _amount(_text(root, "/*/cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount", ns)),
        "tax_total": _amount(_text(root, "/*/cac:TaxTotal/cbc:TaxAmount", ns)),
        "gross_total": _amount(_text(root, "/*/cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount", ns)),
        "payable": _amount(_text(root, "/*/cac:LegalMonetaryTotal/cbc:PayableAmount", ns)),
        "tax_rates": sorted(
            {
                rate
                for node in root.xpath(
                    "/*/cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent", namespaces=ns
                )
                if (rate := _amount(node.text)) is not None
            }
        ),
        "lines": [
            {
                "description": _text(line, "cac:Item/cbc:Name", ns),
                "quantity": _amount(_text(line, "cbc:InvoicedQuantity | cbc:CreditedQuantity", ns)),
                "unit_price": _amount(_text(line, "cac:Price/cbc:PriceAmount", ns)),
                "net": _amount(_text(line, "cbc:LineExtensionAmount", ns)),
                "tax_rate": _amount(
                    _text(line, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", ns)
                ),
            }
            for line in lines
        ],
    }


def _cii(root: Any) -> dict[str, Any]:
    ns = CII
    agreement = "//ram:ApplicableHeaderTradeAgreement"
    settlement = "//ram:ApplicableHeaderTradeSettlement"
    seller = f"{agreement}/ram:SellerTradeParty"
    totals = f"{settlement}/ram:SpecifiedTradeSettlementHeaderMonetarySummation"
    lines = root.xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)
    if len(lines) > MAX_LINES:
        raise Rejected("too_many_lines")
    return {
        "number": _text(root, "/rsm:CrossIndustryInvoice/rsm:ExchangedDocument/ram:ID", ns),
        "type_code": _text(
            root, "/rsm:CrossIndustryInvoice/rsm:ExchangedDocument/ram:TypeCode", ns
        ),
        "issue_date": _cii_date(
            _text(root, "//rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString", ns)
        ),
        "due_date": _cii_date(
            _text(
                root,
                f"{settlement}/ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString",
                ns,
            )
        ),
        "service_date": _cii_date(
            _text(
                root,
                "//ram:ApplicableHeaderTradeDelivery/ram:ActualDeliverySupplyChainEvent"
                "/ram:OccurrenceDateTime/udt:DateTimeString",
                ns,
            )
        ),
        "currency": _text(root, f"{settlement}/ram:InvoiceCurrencyCode", ns),
        "buyer_reference": _text(root, f"{agreement}/ram:BuyerReference", ns),
        "order_reference": _text(
            root, f"{agreement}/ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID", ns
        ),
        "seller": {
            "name": _text(root, f"{seller}/ram:Name", ns),
            "vat_id": _text(
                root, f"{seller}/ram:SpecifiedTaxRegistration/ram:ID[@schemeID='VA']", ns
            ),
            "tax_number": _text(
                root, f"{seller}/ram:SpecifiedTaxRegistration/ram:ID[@schemeID='FC']", ns
            ),
            "street": _text(root, f"{seller}/ram:PostalTradeAddress/ram:LineOne", ns),
            "postal_code": _text(root, f"{seller}/ram:PostalTradeAddress/ram:PostcodeCode", ns),
            "city": _text(root, f"{seller}/ram:PostalTradeAddress/ram:CityName", ns),
            "country": _text(root, f"{seller}/ram:PostalTradeAddress/ram:CountryID", ns),
            "email": _text(
                root,
                f"{seller}/ram:URIUniversalCommunication/ram:URIID[@schemeID='EM'] | {seller}"
                "/ram:DefinedTradeContact/ram:EmailURIUniversalCommunication/ram:URIID",
                ns,
            ),
        },
        "net_total": _amount(_text(root, f"{totals}/ram:TaxBasisTotalAmount", ns)),
        "tax_total": _amount(_text(root, f"{totals}/ram:TaxTotalAmount", ns)),
        "gross_total": _amount(_text(root, f"{totals}/ram:GrandTotalAmount", ns)),
        "payable": _amount(_text(root, f"{totals}/ram:DuePayableAmount", ns)),
        "tax_rates": sorted(
            {
                rate
                for node in root.xpath(
                    f"{settlement}/ram:ApplicableTradeTax/ram:RateApplicablePercent", namespaces=ns
                )
                if (rate := _amount(node.text)) is not None
            }
        ),
        "lines": [
            {
                "description": _text(line, "ram:SpecifiedTradeProduct/ram:Name", ns),
                "quantity": _amount(
                    _text(line, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity", ns)
                ),
                "unit_price": _amount(
                    _text(
                        line,
                        "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice"
                        "/ram:ChargeAmount",
                        ns,
                    )
                ),
                "net": _amount(
                    _text(
                        line,
                        "ram:SpecifiedLineTradeSettlement"
                        "/ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount",
                        ns,
                    )
                ),
                "tax_rate": _amount(
                    _text(
                        line,
                        "ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax"
                        "/ram:RateApplicablePercent",
                        ns,
                    )
                ),
            }
            for line in lines
        ],
    }


def parse_xml(content: bytes) -> tuple[str, dict[str, Any]]:
    """Returns the syntax (`ubl` or `cii`) and the fields."""
    if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise Rejected("dtd_not_allowed")
    try:
        root = etree.fromstring(content, _parser())
    except etree.XMLSyntaxError:
        raise Rejected("invalid_xml") from None
    tree = root.getroottree()
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:
        raise Rejected("dtd_not_allowed")
    if root.tag == f"{{{UBL['inv']}}}Invoice":
        return "ubl", _ubl(root)
    if root.tag == f"{{{UBL['cn']}}}CreditNote":
        # A credit note stays one, also without its type code.
        fields = _ubl(root)
        return "ubl", fields | {"type_code": fields["type_code"] or "381"}
    if root.tag == f"{{{CII['rsm']}}}CrossIndustryInvoice":
        return "cii", _cii(root)
    raise Rejected("not_an_invoice")


def parse_pdf(content: bytes) -> dict[str, Any]:
    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise Rejected("encrypted_pdf")
        for name, data in reader.attachments.items():
            if name.lower() in EMBEDDED_XML and data:
                syntax, fields = parse_xml(data[0])
                return {
                    "kind": "structured",
                    "container": "pdf",
                    "syntax": syntax,
                    "invoice": fields,
                }
        pages = reader.pages
        if len(pages) > MAX_PAGES:
            raise Rejected("too_many_pages")
        text = "\n".join(page.extract_text() or "" for page in pages).strip()
    except Rejected:
        raise
    except Exception:
        raise Rejected("unreadable_pdf") from None
    if not text:
        raise Rejected("no_text")
    return {"kind": "text", "text": text[:MAX_TEXT_CHARS], "pages": len(pages)}


def parse(content: bytes) -> dict[str, Any]:
    """The result for one file: structured fields, plain text or a rejection."""
    try:
        if content.startswith(b"%PDF-"):
            return parse_pdf(content)
        head = content.lstrip(b"\xef\xbb\xbf \t\r\n")[:1]
        if head == b"<":
            syntax, fields = parse_xml(content)
            return {"kind": "structured", "container": "xml", "syntax": syntax, "invoice": fields}
        raise Rejected("unsupported_format")
    except Rejected as rejection:
        return {"kind": "rejected", "reason": rejection.reason}
