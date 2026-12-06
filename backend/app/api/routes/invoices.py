"""Incoming invoices (milestone 6): upload, list and details. Area and role are checked for each
request; the file itself is never sent back, because it comes from outside."""

import uuid
from typing import Annotated, Final
from urllib.parse import unquote

from fastapi import APIRouter, Header, HTTPException, Request, status

from app.api.routes.work import _case, _names
from app.api.schemas import AccountResponse, InvoiceOptionsResponse, InvoiceResponse, IssueResponse
from app.api.security import CurrentUser, StateDep, WritingUser, to_decider
from app.approvals.interface import BOOK_INVOICE, NotAllowedError, may_decide
from app.workflows.interface import (
    INVOICE_TASK,
    ISSUE_TEXTS,
    MAX_INVOICE_BYTES,
    CaseInfo,
    InvoiceDetails,
)

router = APIRouter(tags=["invoices"])

# What the browser sends as Content-Type; the server decides by the content itself.
_ACCEPTED: Final = frozenset({"application/pdf", "application/xml", "text/xml"})


async def _body(request: Request) -> bytes:
    """The raw body, at most MAX_INVOICE_BYTES; Caddy limits it as well."""
    received = bytearray()
    async for chunk in request.stream():
        received += chunk
        if len(received) > MAX_INVOICE_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Die Datei ist größer als 5 MB.")
    return bytes(received)


def _invoice(
    info: CaseInfo, details: InvoiceDetails, names: dict[uuid.UUID, str]
) -> InvoiceResponse:
    return InvoiceResponse(
        case=_case(info, names),
        source="mail" if details.source == "mail" else "upload",
        file_name=details.file_name,
        media_type=details.media_type,
        size=details.size,
        sha256=details.sha256,
        mail_sender=details.mail_sender,
        read=details.read,
        read_reason=details.read_reason,
        fields_source=details.fields_source,
        fields=details.fields,
        supplier=details.supplier,
        order_total=details.order_total,
        issues=[
            IssueResponse(code=code, text=ISSUE_TEXTS.get(code, code)) for code in details.issues
        ],
        proposal=details.proposal,
        query_case_id=details.query_case_id,
    )


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
async def upload_invoice(
    request: Request,
    state: StateDep,
    user: WritingUser,
    x_request_id: Annotated[uuid.UUID, Header()],
    x_file_name: Annotated[str, Header(min_length=1, max_length=1_000)],
) -> InvoiceResponse:
    """The file as the raw body (PDF or XML up to 5 MB).

    The same request ID creates no second case.
    """
    if not may_decide(BOOK_INVOICE, to_decider(user)):
        raise NotAllowedError
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in _ACCEPTED:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Nur PDF- oder XML-Dateien.")
    content = await _body(request)
    async with state.privacy.keep_account(user.id):
        info = await state.workflows.invoices.create(
            user_id=user.id,
            request_id=x_request_id,
            file_name=unquote(x_file_name),
            content=content,
        )
    state.workflows.wake()
    details = await state.workflows.invoices.details(info.id)
    if details is None:  # pragma: no cover - created in the same request
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.")
    return _invoice(info, details, {user.id: user.display_name})


@router.get("/invoices")
async def list_invoices(state: StateDep, user: CurrentUser) -> list[InvoiceResponse]:
    cases = [
        c for c in await state.workflows.cases.list_cases(user.areas) if c.task == INVOICE_TASK
    ]
    found = await state.workflows.invoices.details_many([c.id for c in cases])
    names = await _names(state, (c.requested_by for c in cases))
    return [_invoice(c, found[c.id], names) for c in cases if c.id in found]


@router.get("/invoices/{case_id}")
async def get_invoice(case_id: uuid.UUID, state: StateDep, user: CurrentUser) -> InvoiceResponse:
    """For an invoice case or the follow-up case with the query about it."""
    info = await state.workflows.cases.get(case_id, user.areas)
    details = await state.workflows.invoices.details(case_id) if info.task == INVOICE_TASK else None
    if details is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nicht gefunden.")
    return _invoice(info, details, await _names(state, [info.requested_by]))


@router.get("/invoice-options")
async def invoice_options(state: StateDep, _: CurrentUser) -> InvoiceOptionsResponse:
    accounts = (await state.approvals.current_policy()).invoice_accounts
    return InvoiceOptionsResponse(
        accounts=[AccountResponse(number=n, name=name) for n, name in accounts.items()]
    )
