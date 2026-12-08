"""A small ERPNext (decision 0055): the part of the Frappe REST API the pipeline template reads.

Paths, the envelope `{"data": ...}`, `fields` and `filters` as JSON and the header
`Authorization: token <api key>:<api secret>` follow the Frappe documentation (framework/user/en/
api/rest). The doctypes and their fields follow ERPNext (Item, Item Price, Bin, Purchase Order,
Supplier). The data are those of the mock ERP and the mock CRM: the same suppliers, VAT IDs and
orders as the test invoices; the supplier of an order is named by its supplier name, as in
ERPNext by default. Only test data; the API key is `mock`, the secret the mocks' token.
"""

import json
import secrets
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep
from mock_systems.models import CrmContact, ErpArticle, ErpPurchaseOrder

_PREFIX: Final = "token mock:"
# The states of the mock ERP as ERPNext names them for a purchase order.
_STATUS: Final = {"open": "To Receive and Bill", "received": "To Bill"}
_WAREHOUSE: Final = "Lager - BW"
_PRICE_LIST: Final = "Standard Selling"


def require_erpnext_token(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> None:
    expected: str = request.app.state.token
    given = (authorization or "").removeprefix(_PREFIX)
    if not (authorization or "").startswith(_PREFIX) or not secrets.compare_digest(
        given.encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="authentication failed")


router = APIRouter(
    prefix="/erpnext/api/resource",
    tags=["erpnext"],
    dependencies=[Depends(require_erpnext_token)],
)


def _missing() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail={"exc_type": "DoesNotExistError"})


def _filters(raw: str) -> dict[str, Any]:
    """Only `[["field", "=", value], ...]`, as the template sends them."""
    try:
        parsed = json.loads(raw)
        return {field: value for field, operator, value in parsed if operator == "="}
    except (ValueError, TypeError) as exc:
        raise HTTPException(status.HTTP_417_EXPECTATION_FAILED, detail="invalid filters") from exc


async def _supplier_name(session: Any, number: str) -> str:
    contact = await session.get(CrmContact, number)
    return number if contact is None else contact.company_name


@router.get("/Item/{name}")
async def get_item(name: str, sessions: SessionsDep) -> dict[str, Any]:
    async with sessions.begin() as session:
        article = await session.get(ErpArticle, name)
        if article is None:
            raise _missing()
        return {
            "data": {
                "name": article.sku,
                "item_code": article.sku,
                "item_name": article.title,
                "stock_uom": article.unit,
                "item_group": "Produkte",
            }
        }


@router.get("/Item Price")
async def list_item_prices(
    sessions: SessionsDep,
    filters: Annotated[str, Query()] = "[]",
    fields: Annotated[str, Query()] = '["name"]',
) -> dict[str, Any]:
    wanted = _filters(filters)
    async with sessions.begin() as session:
        article = await session.get(ErpArticle, str(wanted.get("item_code", "")))
    rows = []
    if article is not None and wanted.get("selling", 1) == 1:
        rows.append(
            {
                "name": f"IP-{article.sku}",
                "item_code": article.sku,
                "price_list": _PRICE_LIST,
                "price_list_rate": float(article.sales_price),
                "currency": "EUR",
                "uom": article.unit,
            }
        )
    keys = json.loads(fields)
    return {"data": [{key: row.get(key) for key in keys} for row in rows]}


@router.get("/Bin")
async def list_bins(
    sessions: SessionsDep,
    filters: Annotated[str, Query()] = "[]",
    fields: Annotated[str, Query()] = '["name"]',
) -> dict[str, Any]:
    wanted = _filters(filters)
    async with sessions.begin() as session:
        article = await session.get(ErpArticle, str(wanted.get("item_code", "")))
    rows = []
    if article is not None:
        rows.append(
            {
                "name": f"BIN-{article.sku}",
                "item_code": article.sku,
                "warehouse": _WAREHOUSE,
                "actual_qty": float(article.stock_qty),
            }
        )
    keys = json.loads(fields)
    return {"data": [{key: row.get(key) for key in keys} for row in rows]}


@router.get("/Purchase Order/{name}")
async def get_purchase_order(name: str, sessions: SessionsDep) -> dict[str, Any]:
    async with sessions.begin() as session:
        order = await session.get(
            ErpPurchaseOrder, name, options=[selectinload(ErpPurchaseOrder.lines)]
        )
        if order is None:
            raise _missing()
        supplier = await _supplier_name(session, order.supplier_no)
        titles = {
            a.sku: a.title
            for a in await session.scalars(
                select(ErpArticle).where(ErpArticle.sku.in_([line.sku for line in order.lines]))
            )
        }
        return {
            "data": {
                "name": order.po_number,
                "supplier": supplier,
                "supplier_name": supplier,
                "transaction_date": order.order_date.isoformat(),
                "currency": order.currency,
                "status": _STATUS.get(order.order_state, "Completed"),
                "items": [
                    {
                        "idx": line.line_no,
                        "item_code": line.sku,
                        "item_name": titles.get(line.sku, line.sku),
                        "qty": float(line.quantity),
                        "rate": float(line.purchase_price),
                    }
                    for line in order.lines
                ],
            }
        }


@router.get("/Supplier/{name}")
async def get_supplier(name: str, sessions: SessionsDep) -> dict[str, Any]:
    async with sessions.begin() as session:
        contact = await session.scalar(
            select(CrmContact).where(
                CrmContact.company_name == name, CrmContact.record_type == "supplier"
            )
        )
        if contact is None:
            raise _missing()
        return {
            "data": {
                "name": contact.company_name,
                "supplier_name": contact.company_name,
                "tax_id": contact.tax_id,
                "supplier_group": "Lieferanten",
            }
        }
