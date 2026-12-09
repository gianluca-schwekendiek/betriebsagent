"""A small Gmail (decision 0060): Google's sign-in and the parts of the Gmail API v1 the template
uses. Paths, the message resource (`payload` with `headers` and `parts`, bodies as base64url,
`internalDate` in milliseconds as a string), the search words `in:inbox` and `after:<seconds>`
and `Authorization: Bearer <token>` follow Google's documentation (gmail/api/reference/rest/v1).
Only test data. The sign-in hands out a fixed code; the access token is the mocks' token, so the
pipelines of the CI call this mock with a credential like a real one.
"""

import base64
import hashlib
import re
import secrets
import time
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import getaddresses, make_msgid
from typing import Annotated, Any, Final
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mock_systems.deps import SessionsDep, require_token
from mock_systems.models import GmailAttachment, GmailMessage, gmail_id_seq

OWN_ADDRESS: Final = "postfach@agent.beispiel.test"
CODE: Final = "mock-code"
REFRESH_TOKEN: Final = "mock-refresh-token"  # noqa: S105 - a fixed value of the mock
_PREFIX: Final = "Bearer "
# The labels of this mailbox: Gmail's system labels and the user label of the invoices.
LABELS: Final = {"INBOX": "INBOX", "SENT": "SENT", "DRAFT": "DRAFT", "Label_1": "Rechnungen"}
_AFTER: Final = re.compile(r"\bafter:(\d+)\b")
_MAX_RESULTS: Final = 500


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _from_b64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def require_bearer(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    expected: str = request.app.state.token
    given = (authorization or "").removeprefix(_PREFIX)
    if not (authorization or "").startswith(_PREFIX) or not secrets.compare_digest(
        given.encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")


sign_in = APIRouter(prefix="/gmail", tags=["gmail"])
router = APIRouter(
    prefix="/gmail/gmail/v1/users/me", tags=["gmail"], dependencies=[Depends(require_bearer)]
)
test_router = APIRouter(prefix="/gmail/test", tags=["gmail"], dependencies=[Depends(require_token)])


@sign_in.get("/authorize")
async def authorize(redirect_uri: str, state: str, response_type: str = "code") -> Any:
    """Google's consent screen, already agreed: back to the app with the code."""
    if response_type != "code":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="unsupported_response_type")
    query = urlencode({"code": CODE, "state": state})
    return RedirectResponse(f"{redirect_uri}?{query}", status.HTTP_302_FOUND)


@sign_in.post("/token")
async def token(request: Request) -> JSONResponse:
    """The token endpoint, form-encoded like Google's; refresh as well as the first exchange."""
    form = {key: values[0] for key, values in parse_qs((await request.body()).decode()).items()}
    grant = form.get("grant_type")
    valid = (grant == "authorization_code" and form.get("code") == CODE) or (
        grant == "refresh_token" and form.get("refresh_token") == REFRESH_TOKEN
    )
    if not valid or not form.get("client_id") or not form.get("client_secret"):
        return JSONResponse({"error": "invalid_grant"}, status.HTTP_400_BAD_REQUEST)
    answer = {
        "access_token": request.app.state.token,
        "expires_in": 3599,
        "token_type": "Bearer",
        "scope": "https://mail.google.com/",
    }
    if grant == "authorization_code":
        answer["refresh_token"] = REFRESH_TOKEN
    return JSONResponse(answer)


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Requested entity was not found.")


async def _message(session: AsyncSession, message_id: str) -> GmailMessage:
    row = await session.get(
        GmailMessage, message_id, options=[selectinload(GmailMessage.attachments)]
    )
    if row is None:
        raise _not_found()
    return row


def _headers(row: GmailMessage) -> list[dict[str, str]]:
    headers = {
        "From": row.sender,
        "To": ", ".join(row.recipients),
        "Subject": row.subject,
        "Date": time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(row.internal_date / 1000)),
        "Message-ID": row.message_id_header,
    }
    if row.cc:
        headers["Cc"] = ", ".join(row.cc)
    if row.in_reply_to_header:
        headers["In-Reply-To"] = row.in_reply_to_header
    if row.references_header:
        headers["References"] = row.references_header
    if row.list_unsubscribe:
        headers["List-Unsubscribe"] = "<mailto:abmelden@beispiel.test>"
    return [{"name": name, "value": value} for name, value in headers.items()]


def _resource(row: GmailMessage, fmt: str) -> dict[str, Any]:
    resource: dict[str, Any] = {
        "id": row.id,
        "threadId": row.thread_id,
        "labelIds": row.label_ids,
        "snippet": row.body[:100],
        "internalDate": str(row.internal_date),
    }
    if fmt == "minimal":
        return resource
    text = row.body.encode()
    parts: list[dict[str, Any]] = [
        {
            "partId": "0",
            "mimeType": "text/plain",
            "filename": "",
            "headers": [{"name": "Content-Type", "value": "text/plain; charset=UTF-8"}],
            "body": {"size": len(text), "data": _b64url(text)},
        }
    ]
    parts += [
        {
            "partId": str(index),
            "mimeType": attachment.mime_type,
            "filename": attachment.filename,
            "headers": [{"name": "Content-Type", "value": attachment.mime_type}],
            "body": {"size": len(attachment.content), "attachmentId": attachment.attachment_id},
        }
        for index, attachment in enumerate(row.attachments, start=1)
    ]
    payload: dict[str, Any] = {"mimeType": "multipart/mixed", "headers": _headers(row)}
    if fmt == "full":
        payload |= {"body": {"size": 0}, "parts": parts}
    resource["payload"] = payload
    return resource


@router.get("/profile")
async def profile() -> dict[str, Any]:
    return {"emailAddress": OWN_ADDRESS, "messagesTotal": 0, "threadsTotal": 0}


@router.get("/labels")
async def labels() -> dict[str, Any]:
    return {
        "labels": [
            {"id": label, "name": name, "type": "system" if label == name else "user"}
            for label, name in LABELS.items()
        ]
    }


@router.get("/messages")
async def list_messages(
    sessions: SessionsDep,
    q: str = "",
    maxResults: Annotated[int, Query(ge=1, le=_MAX_RESULTS)] = 100,  # noqa: N803 - Gmail's name
    pageToken: Annotated[str, Query(pattern=r"^[0-9]{1,9}$")] = "0",  # noqa: N803 - Gmail's name
) -> dict[str, Any]:
    """Newest first, like Gmail; understands `in:inbox` and `after:<seconds>`, in pages (the
    mock's page token is the offset)."""
    statement = select(GmailMessage).order_by(
        GmailMessage.internal_date.desc(), GmailMessage.id.desc()
    )
    async with sessions.begin() as session:
        rows = list(await session.scalars(statement))
    if "in:inbox" in q:
        rows = [row for row in rows if "INBOX" in row.label_ids]
    if (after := _AFTER.search(q)) is not None:
        rows = [row for row in rows if row.internal_date > int(after[1]) * 1000]
    start = int(pageToken)
    page = rows[start : start + maxResults]
    answer: dict[str, Any] = {"resultSizeEstimate": len(rows)}
    if page:
        answer["messages"] = [{"id": row.id, "threadId": row.thread_id} for row in page]
    if start + maxResults < len(rows):
        answer["nextPageToken"] = str(start + maxResults)
    return answer


@router.get("/messages/{message_id}")
async def get_message(message_id: str, sessions: SessionsDep, format: str = "full") -> Any:  # noqa: A002
    if format not in {"full", "metadata", "minimal"}:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Invalid value for format")
    async with sessions.begin() as session:
        return _resource(await _message(session, message_id), format)


@router.get("/messages/{message_id}/attachments/{attachment_id}")
async def get_attachment(message_id: str, attachment_id: str, sessions: SessionsDep) -> Any:
    async with sessions.begin() as session:
        row = await _message(session, message_id)
    for attachment in row.attachments:
        if attachment.attachment_id == attachment_id:
            content = attachment.content
            return {"size": len(content), "data": _b64url(content)}
    raise _not_found()


class _Raw(BaseModel):
    model_config = ConfigDict(extra="ignore")

    raw: str = Field(min_length=1, max_length=10_000_000)
    threadId: str | None = None  # noqa: N815 - Gmail's name


class _Draft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: _Raw


async def _store_raw(session: AsyncSession, data: _Raw, label: str) -> GmailMessage:
    """A mail the app wrote, as RFC 2822 in base64url; a thread it answers must exist."""
    try:
        parsed = message_from_bytes(_from_b64url(data.raw), policy=policy.default)
    except ValueError, TypeError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Invalid raw") from None
    if not isinstance(parsed, EmailMessage):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Invalid raw")
    body = parsed.get_body(preferencelist=("plain",))
    to = [address for _, address in getaddresses(parsed.get_all("To", []))]
    if not to or body is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Recipient address required")
    number = await session.scalar(select(gmail_id_seq.next_value()))
    own = f"{number:016x}"
    thread = own
    if data.threadId is not None:
        if await session.get(GmailMessage, data.threadId) is None and not await session.scalar(
            select(GmailMessage.id).where(GmailMessage.thread_id == data.threadId).limit(1)
        ):
            raise _not_found()
        thread = data.threadId
    row = GmailMessage(
        id=own,
        thread_id=thread,
        label_ids=[label],
        internal_date=int(time.time() * 1000),
        sender=OWN_ADDRESS,
        recipients=to,
        cc=[address for _, address in getaddresses(parsed.get_all("Cc", []))],
        subject=str(parsed["Subject"] or ""),
        body=body.get_content(),
        message_id_header=make_msgid(domain="agent.beispiel.test"),
        in_reply_to_header=parsed["In-Reply-To"],
        references_header=parsed["References"],
        attachments=[],
    )
    session.add(row)
    await session.flush()
    return row


@router.post("/messages/send")
async def send(data: _Raw, sessions: SessionsDep) -> dict[str, Any]:
    async with sessions.begin() as session:
        row = await _store_raw(session, data, "SENT")
        return {"id": row.id, "threadId": row.thread_id, "labelIds": row.label_ids}


@router.post("/drafts")
async def create_draft(data: _Draft, sessions: SessionsDep) -> dict[str, Any]:
    async with sessions.begin() as session:
        row = await _store_raw(session, data.message, "DRAFT")
        message = {"id": row.id, "threadId": row.thread_id, "labelIds": row.label_ids}
        return {"id": f"r-{row.id}", "message": message}


class _FileIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    mime_type: str = Field(min_length=1, max_length=100)
    content: str  # base64


class DeliverIn(BaseModel):
    """Test helper: a mail from outside, optionally answering another one of the mailbox."""

    sender: str = Field(min_length=3, max_length=320)
    cc: list[str] = Field(default_factory=list, max_length=20)
    subject: str = Field(max_length=300)
    body: str = Field(default="", max_length=20_000)
    labels: list[str] = Field(default_factory=lambda: ["INBOX"], max_length=10)
    list_unsubscribe: bool = False
    in_reply_to: str | None = Field(default=None, max_length=16)
    attachments: list[_FileIn] = Field(default_factory=list, max_length=10)


@test_router.post("/deliver", status_code=status.HTTP_201_CREATED)
async def deliver(data: DeliverIn, sessions: SessionsDep) -> dict[str, str]:
    async with sessions.begin() as session:
        number = await session.scalar(select(gmail_id_seq.next_value()))
        own = f"{number:016x}"
        thread, in_reply_to = own, None
        if data.in_reply_to is not None:
            parent = await _message(session, data.in_reply_to)
            thread, in_reply_to = parent.thread_id, parent.message_id_header
        files = [base64.b64decode(item.content, validate=True) for item in data.attachments]
        session.add(
            GmailMessage(
                id=own,
                thread_id=thread,
                label_ids=[label for label in data.labels if label in LABELS],
                internal_date=int(time.time() * 1000),
                sender=data.sender,
                recipients=[OWN_ADDRESS],
                cc=data.cc,
                subject=data.subject,
                body=data.body,
                message_id_header=make_msgid(domain="beispiel.test"),
                in_reply_to_header=in_reply_to,
                references_header=in_reply_to,
                list_unsubscribe=data.list_unsubscribe,
                attachments=[
                    GmailAttachment(
                        position=index,
                        attachment_id=hashlib.sha256(f"{own}:{index}".encode()).hexdigest()[:32],
                        filename=item.filename,
                        mime_type=item.mime_type,
                        content=content,
                    )
                    for index, (item, content) in enumerate(
                        zip(data.attachments, files, strict=True), start=1
                    )
                ],
            )
        )
        await session.flush()
        return {"id": own, "threadId": thread}
