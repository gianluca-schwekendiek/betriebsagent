"""The example data is consistent across systems and clearly fictitious (no database needed)."""

from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from mock_systems.models import (
    AccountingDocument,
    AccountingDocumentLine,
    Base,
    CrmContact,
    ErpArticle,
    ErpPurchaseOrder,
    ErpPurchaseOrderLine,
    SupportTicket,
    ZammadArticle,
    ZammadTicket,
)
from mock_systems.seed import load_seed

SEED_DIR = Path(__file__).resolve().parents[3] / "data" / "seed"
type Seed = dict[type[Base], list[dict[str, Any]]]


@pytest.fixture(scope="module")
def seed() -> Seed:
    return dict(load_seed(SEED_DIR))


def test_expected_row_counts(seed: Seed) -> None:
    assert {model.__name__: len(rows) for model, rows in seed.items()} == {
        "CrmContact": 15,
        "ErpArticle": 20,
        "ErpPurchaseOrder": 10,
        "ErpPurchaseOrderLine": 14,
        "AccountingDocument": 6,
        "AccountingDocumentLine": 9,
        "SupportTicket": 12,
        "ZammadTicket": 4,
        "ZammadArticle": 6,
    }


def test_references_between_systems_exist(seed: Seed) -> None:
    contacts = {row["contact_no"]: row["record_type"] for row in seed[CrmContact]}
    skus = {row["sku"] for row in seed[ErpArticle]}
    orders = {row["po_number"]: row["supplier_no"] for row in seed[ErpPurchaseOrder]}
    assert all(contacts[supplier] == "supplier" for supplier in orders.values())
    assert all(row["sku"] in skus for row in seed[ErpPurchaseOrderLine])
    assert all(orders[row["po_number"]] == row["partner_no"] for row in seed[AccountingDocument])
    for ticket in seed[SupportTicket]:
        assert ticket["contact_no"] is None or contacts[ticket["contact_no"]] == "customer"


def test_document_totals_match_lines_and_orders(seed: Seed) -> None:
    net: defaultdict[str, Decimal] = defaultdict(Decimal)
    tax: defaultdict[str, Decimal] = defaultdict(Decimal)
    ordered: defaultdict[str, Decimal] = defaultdict(Decimal)
    for line in seed[AccountingDocumentLine]:
        amount = line["quantity"] * line["unit_price"]
        net[line["doc_id"]] += amount
        tax[line["doc_id"]] += amount * line["tax_rate"] / 100
    for line in seed[ErpPurchaseOrderLine]:
        ordered[line["po_number"]] += line["quantity"] * line["purchase_price"]
    for doc in seed[AccountingDocument]:
        assert doc["net_total"] == net[doc["doc_id"]] == ordered[doc["po_number"]]
        assert doc["tax_total"] == tax[doc["doc_id"]]
        assert doc["gross_total"] == doc["net_total"] + doc["tax_total"]


def test_contacts_are_fictitious(seed: Seed) -> None:
    for contact in seed[CrmContact]:
        assert contact["email"].endswith(".beispiel.test")
        assert contact["phone"].startswith("+49 30 0000")
        assert contact["tax_id"] is None or contact["tax_id"].startswith("DE000")


def test_every_zammad_article_belongs_to_a_seeded_ticket(seed: Seed) -> None:
    tickets = {row["id"] for row in seed[ZammadTicket]}
    assert {row["ticket_id"] for row in seed[ZammadArticle]} <= tickets
    assert all(isinstance(row["internal"], bool) for row in seed[ZammadArticle])
