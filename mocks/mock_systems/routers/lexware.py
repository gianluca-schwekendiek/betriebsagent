"""A small Lexware Office (decision 0055): the part of the Public API the pipeline templates use.

Paths, field names, the envelope of lists (content, page, size), IDs as UUIDs, dates as
`yyyy-MM-ddT00:00:00.000+01:00`, errors as an `IssueList` and the header `Authorization: Bearer
<API key>` follow the Lexware documentation (developers.lexware.io/docs). A voucher must add up
exactly, with the tax computed per tax rate (column method); the mock knows only purchase
invoices with net amounts. Not confirmed by the documentation: the status codes of creating a
voucher (here 200) and of uploading its file (here 202 with `id` and `voucherId`), and whether a
contact with only the vendor role may be used (here it may). The contacts are those of the mock
CRM; their IDs are derived from their numbers. Only test data; the API key is the mocks' token.
"""

import email.parser
import email.policy
import hashlib
import secrets
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep
from mock_systems.models import CrmContact, LexwareVoucher, LexwareVoucherFile, utc_now

_PREFIX: Final = "Bearer "
_NAMESPACE: Final = uuid.UUID("6f1c2d34-5a6b-4c7d-8e9f-0a1b2c3d4e5f")
_ORGANIZATION: Final = "a1b2c3d4-0000-4000-8000-00000000b001"
_CENT: Final = Decimal("0.01")
_TAX_RATES: Final = frozenset({Decimal(0), Decimal(5), Decimal(7), Decimal(16), Decimal(19)})
_MAX_FILE: Final = 5_000_000
_DATE_LENGTH: Final = 10
_MAX_NUMBER: Final = 50
_MEDIA_TYPES: Final = frozenset(
    {"application/pdf", "application/xml", "text/xml", "image/jpeg", "image/png"}
)
_READ_ONLY: Final = ("id", "organizationId", "files", "createdDate", "updatedDate")
# Posting categories of the test company: what accounts 6815 and 6800 are booked on.
CATEGORIES: Final[tuple[dict[str, Any], ...]] = (
    {
        "id": "a5f3c3a0-6815-4c6e-9d1e-000000006815",
        "name": "Bürobedarf",
        "type": "outgo",
        "contactRequired": False,
        "splitAllowed": True,
        "groupName": "Sonstige Ausgaben",
    },
    {
        "id": "a5f3c3a0-6800-4c6e-9d1e-000000006800",
        "name": "Porto",
        "type": "outgo",
        "contactRequired": False,
        "splitAllowed": True,
        "groupName": "Sonstige Ausgaben",
    },
    {
        "id": "a5f3c3a0-8400-4c6e-9d1e-000000008400",
        "name": "Einnahmen",
        "type": "income",
        "contactRequired": False,
        "splitAllowed": True,
        "groupName": "Einnahmen",
    },
)
_OUTGO: Final = frozenset(c["id"] for c in CATEGORIES if c["type"] == "outgo")


def require_lexware_key(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> None:
    expected: str = request.app.state.token
    given = (authorization or "").removeprefix(_PREFIX)
    if not (authorization or "").startswith(_PREFIX) or not secrets.compare_digest(
        given.encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


router = APIRouter(
    prefix="/lexware/v1", tags=["lexware"], dependencies=[Depends(require_lexware_key)]
)


def contact_id(number: str) -> str:
    """The UUID of a contact of the mock CRM."""
    return str(uuid.uuid5(_NAMESPACE, number))


def _issues(code: int, key: str, *sources: str) -> JSONResponse:
    issues = [{"i18nKey": key, "source": source, "type": key} for source in sources]
    return JSONResponse(status_code=code, content={"IssueList": issues})


def _when(day: date) -> str:
    return f"{day.isoformat()}T00:00:00.000+01:00"


def _stamp() -> str:
    return utc_now().isoformat(timespec="milliseconds")


def _amount(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number == number.quantize(_CENT) else None


def _day(value: object) -> date | None:
    try:
        if isinstance(value, str) and len(value) == _DATE_LENGTH:
            return date.fromisoformat(value)
        return None
    except ValueError:
        return None


async def _contacts(sessions: Any) -> list[CrmContact]:
    async with sessions.begin() as session:
        return list(await session.scalars(select(CrmContact).order_by(CrmContact.company_name)))


def _checked_items(items: object) -> list[dict[str, Any]] | None:
    if not isinstance(items, list) or not items:
        return None
    checked = []
    for item in items:
        if not isinstance(item, dict):
            return None
        amount, tax = _amount(item.get("amount")), _amount(item.get("taxAmount"))
        rate = _amount(item.get("taxRatePercent"))
        if amount is None or tax is None or rate not in _TAX_RATES:
            return None
        if item.get("categoryId") not in _OUTGO:
            return None
        checked.append({"amount": amount, "tax": tax, "rate": rate, "item": item})
    return checked


def _adds_up(items: list[dict[str, Any]], gross: Decimal, tax: Decimal) -> bool:
    """Per tax rate: the sum of the amounts, then the tax of it (column method)."""
    for rate in {item["rate"] for item in items}:
        group = [item for item in items if item["rate"] == rate]
        net = sum((item["amount"] for item in group), start=Decimal(0))
        expected = (net * rate / 100).quantize(_CENT, rounding=ROUND_HALF_UP)
        if sum((item["tax"] for item in group), start=Decimal(0)) != expected:
            return False
    total_tax = sum((item["tax"] for item in items), start=Decimal(0))
    total_net = sum((item["amount"] for item in items), start=Decimal(0))
    return tax == total_tax and gross == total_net + total_tax


@router.post("/vouchers", response_model=None)
async def create_voucher(  # noqa: PLR0911 (one refusal per documented rule)
    request: Request, sessions: SessionsDep
) -> dict[str, Any] | JSONResponse:
    try:
        body = await request.json()
    except ValueError:
        return _issues(400, "bad_request_error", "body")
    if not isinstance(body, dict):
        return _issues(400, "bad_request_error", "body")
    if read_only := [field for field in _READ_ONLY if field in body]:
        return _issues(406, "validation_failure", *read_only)
    if body.get("type") != "purchaseinvoice" or body.get("taxType") != "net":
        return _issues(406, "validation_failure", "type")
    if body.get("voucherStatus") not in (None, "open"):
        return _issues(406, "validation_failure", "voucherStatus")
    number = body.get("voucherNumber")
    voucher_date, due = (
        _day(body.get("voucherDate")),
        _day(body.get("dueDate") or body.get("voucherDate")),
    )
    gross, tax = _amount(body.get("totalGrossAmount")), _amount(body.get("totalTaxAmount"))
    items = _checked_items(body.get("voucherItems"))
    if not isinstance(number, str) or not 0 < len(number) <= _MAX_NUMBER:
        return _issues(406, "validation_failure", "voucherNumber")
    if voucher_date is None or due is None or gross is None or tax is None or items is None:
        return _issues(406, "validation_failure", "voucherItems")
    if not _adds_up(items, gross, tax):
        return _issues(406, "validation_failure", "totalGrossAmount")
    if body.get("useCollectiveContact") is True:
        partner, name = None, body.get("contactName")
        if not isinstance(name, str) or not name:
            return _issues(406, "validation_failure", "contactName")
    else:
        known = {contact_id(c.contact_no): c for c in await _contacts(sessions)}
        found = known.get(str(body.get("contactId")))
        if found is None:
            return _issues(406, "missing_entity", "contactId")
        partner, name = str(body["contactId"]), found.company_name
    voucher = LexwareVoucher(
        id=str(uuid.uuid4()),
        voucher_type="purchaseinvoice",
        voucher_status="open",
        voucher_number=number,
        voucher_date=voucher_date,
        due_date=due,
        contact_id=partner,
        contact_name=name,
        tax_type="net",
        total_gross=gross,
        total_tax=tax,
        remark=body.get("remark") if isinstance(body.get("remark"), str) else None,
        items=[item["item"] for item in items],
    )
    async with sessions.begin() as session:
        session.add(voucher)
    now = _stamp()
    return {
        "id": voucher.id,
        "resourceUri": f"https://api.lexware.io/v1/vouchers/{voucher.id}",
        "createdDate": now,
        "updatedDate": now,
        "version": 1,
    }


@router.get("/vouchers/{voucher_id}", response_model=None)
async def get_voucher(voucher_id: str, sessions: SessionsDep) -> dict[str, Any] | JSONResponse:
    async with sessions.begin() as session:
        voucher = await session.get(
            LexwareVoucher, voucher_id, options=[selectinload(LexwareVoucher.files)]
        )
        if voucher is None:
            return JSONResponse(
                status_code=404, content={"message": "Requested resource does not exist (anymore)"}
            )
        created = voucher.created_at.isoformat(timespec="milliseconds")
        return {
            "id": voucher.id,
            "organizationId": _ORGANIZATION,
            "type": voucher.voucher_type,
            "voucherStatus": voucher.voucher_status,
            "voucherNumber": voucher.voucher_number,
            "voucherDate": _when(voucher.voucher_date),
            "dueDate": _when(voucher.due_date),
            "totalGrossAmount": float(voucher.total_gross),
            "totalTaxAmount": float(voucher.total_tax),
            "taxType": voucher.tax_type,
            "useCollectiveContact": voucher.contact_id is None,
            "contactId": voucher.contact_id,
            "contactName": voucher.contact_name,
            "remark": voucher.remark,
            "voucherItems": voucher.items,
            "files": [file.id for file in voucher.files],
            "createdDate": created,
            "updatedDate": created,
            "version": 1,
        }


def _file_part(content_type: str, raw: bytes) -> tuple[str, str, bytes] | None:
    """The one form field `file` of a multipart body: name, media type, content."""
    head = f"Content-Type: {content_type}\r\n\r\n".encode("latin-1")
    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(head + raw)
    if not message.is_multipart():
        return None
    parts = [
        part
        for part in message.iter_parts()
        if part.get_param("name", header="content-disposition") == "file"
    ]
    if len(parts) != 1:
        return None
    (part,) = parts
    content = part.get_payload(decode=True)
    if not isinstance(content, bytes):
        return None
    return part.get_filename() or "file", part.get_content_type(), content


@router.post(
    "/vouchers/{voucher_id}/files", status_code=status.HTTP_202_ACCEPTED, response_model=None
)
async def upload_file(
    voucher_id: str, request: Request, sessions: SessionsDep
) -> dict[str, str] | JSONResponse:
    content_type = request.headers.get("content-type", "")
    if not content_type.startswith("multipart/form-data"):
        return JSONResponse(status_code=415, content={"message": "Unsupported Media Type"})
    part = _file_part(content_type, await request.body())
    if part is None:
        return _issues(406, "validation_failure", "file")
    name, media_type, content = part
    if media_type not in _MEDIA_TYPES or not 0 < len(content) <= _MAX_FILE:
        return _issues(406, "validation_failure", "file")
    digest = hashlib.sha256(content).hexdigest()
    async with sessions.begin() as session:
        if await session.get(LexwareVoucher, voucher_id) is None:
            return JSONResponse(
                status_code=404, content={"message": "Requested resource does not exist (anymore)"}
            )
        # The same file again: the ID of the one already there (checksum).
        same = await session.scalar(
            select(LexwareVoucherFile).where(LexwareVoucherFile.sha256 == digest)
        )
        if same is not None:
            return {"id": same.id, "voucherId": same.voucher_id}
        stored = LexwareVoucherFile(
            id=str(uuid.uuid4()),
            voucher_id=voucher_id,
            file_name=name[:200],
            media_type=media_type,
            sha256=digest,
            content=content,
        )
        session.add(stored)
    return {"id": stored.id, "voucherId": voucher_id}


def _page(rows: list[dict[str, Any]], page: int, size: int) -> dict[str, Any]:
    chunk = rows[page * size : (page + 1) * size]
    pages = max(1, -(-len(rows) // size))
    return {
        "content": chunk,
        "first": page == 0,
        "last": page >= pages - 1,
        "totalPages": pages,
        "totalElements": len(rows),
        "numberOfElements": len(chunk),
        "size": size,
        "number": page,
    }


@router.get("/voucherlist")
async def voucherlist(
    sessions: SessionsDep,
    *,
    voucher_type: Annotated[str, Query(alias="voucherType")],
    voucher_status: Annotated[str, Query(alias="voucherStatus")],
    voucher_number: Annotated[str | None, Query(alias="voucherNumber", max_length=50)] = None,
    page: Annotated[int, Query(ge=0)] = 0,
    size: Annotated[int, Query(ge=1, le=250)] = 25,
) -> dict[str, Any]:
    types = set(voucher_type.split(","))
    states = set(voucher_status.split(","))
    stmt = select(LexwareVoucher).order_by(LexwareVoucher.voucher_date, LexwareVoucher.id)
    if voucher_number is not None:
        stmt = stmt.where(LexwareVoucher.voucher_number == voucher_number)
    async with sessions.begin() as session:
        vouchers = (await session.scalars(stmt)).all()
    rows = [
        {
            "id": v.id,
            "voucherType": v.voucher_type,
            "voucherStatus": v.voucher_status,
            "voucherNumber": v.voucher_number,
            "voucherDate": _when(v.voucher_date),
            "createdDate": v.created_at.isoformat(timespec="milliseconds"),
            "updatedDate": v.created_at.isoformat(timespec="milliseconds"),
            "dueDate": _when(v.due_date),
            "contactId": v.contact_id,
            "contactName": v.contact_name,
            "totalAmount": float(v.total_gross),
            "openAmount": float(v.total_gross),
            "currency": "EUR",
            "archived": False,
        }
        for v in vouchers
        if v.voucher_type in types and ("any" in states or v.voucher_status in states)
    ]
    return _page(rows, page, size)


@router.get("/contacts", response_model=None)
async def contacts(
    sessions: SessionsDep,
    *,
    vendor: bool | None = None,
    customer: bool | None = None,
    name: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=0)] = 0,
    size: Annotated[int, Query(ge=1, le=250)] = 25,
) -> dict[str, Any] | JSONResponse:
    if name is not None and len(name) < 3:  # noqa: PLR2004 (documented minimum)
        return _issues(400, "bad_request_error", "name")
    rows = []
    for c in await _contacts(sessions):
        supplier = c.record_type == "supplier"
        if vendor is not None and vendor != supplier:
            continue
        if customer is not None and customer == supplier:
            continue
        if name is not None and name.casefold() not in c.company_name.casefold():
            continue
        role = "vendor" if supplier else "customer"
        rows.append(
            {
                "id": contact_id(c.contact_no),
                "organizationId": _ORGANIZATION,
                "version": 1,
                "roles": {role: {"number": int(c.contact_no.split("-", 1)[1])}},
                "company": {
                    "name": c.company_name,
                    "taxNumber": None,
                    "vatRegistrationId": c.tax_id,
                    "allowTaxFreeInvoices": False,
                    "contactPersons": [],
                },
                "addresses": {
                    "billing": [
                        {
                            "street": c.street,
                            "zip": c.postal_code,
                            "city": c.city,
                            "countryCode": c.country_code,
                        }
                    ]
                },
                "archived": False,
            }
        )
    return _page(rows, page, size)


@router.get("/posting-categories")
async def posting_categories() -> list[dict[str, Any]]:
    return list(CATEGORIES)
