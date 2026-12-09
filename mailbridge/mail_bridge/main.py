"""Entry point: `uvicorn --factory mail_bridge.main:create_app` (decision 0061).

Reachable only from n8n, on the compose network `mail`. Each request brings the mailbox's address
and password as Basic Auth; they live only as long as the request. The answers have the form of
the pipelines (`{"items": [...]}` or `{"error": code}`). Logged are only the operation, the
provider, the status, the number of mails and the time, never an address or any content.
"""

import datetime as dt
import logging
import os
import re
import time
from collections.abc import Callable
from typing import Annotated, Any, Final

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ConfigDict, Field

from mail_bridge import service
from mail_bridge.errors import AUTH, INVALID, NOT_FOUND, UPSTREAM, BridgeError
from mail_bridge.ids import TEST_ID, parse_id
from mail_bridge.imap import Mailbox, check_folder_name
from mail_bridge.providers import Provider, provider

_ADDRESS: Final = re.compile(r"^[^@\s,;<>]{1,64}@[^@\s,;<>]{1,189}$")
_DEFAULT_FOLDER: Final = "Rechnungen"
_log = logging.getLogger("mail_bridge")

Address = Annotated[str, Field(pattern=_ADDRESS.pattern)]
Folder = Annotated[str, Query(min_length=1, max_length=100)]
_basic = HTTPBasic(auto_error=False)
Credentials = Annotated[HTTPBasicCredentials | None, Depends(_basic)]


class DraftBody(BaseModel):
    """The mail as the app's MessageDraft sends it (backend/app/connectors/canonical.py)."""

    model_config = ConfigDict(extra="forbid")

    recipients: list[Address] = Field(min_length=1, max_length=20)
    cc: list[Address] = Field(default_factory=list, max_length=20)
    subject: str = Field(min_length=1, max_length=300, pattern=r"^[^\r\n]*$")
    text: str = Field(min_length=1, max_length=20_000)
    in_reply_to: str | None = Field(default=None, min_length=1, max_length=64)


def _answer(operation: str, key: str, run: Callable[[], list[dict[str, Any]]]) -> JSONResponse:
    started = time.monotonic()
    body: dict[str, Any]
    try:
        items = run()
        status, body = 200, {"items": items}
    except BridgeError as exc:
        status, body, items = exc.status, {"error": exc.code}, []
    except Exception as exc:
        # Only the type: the text may hold the server's answer with the user name.
        _log.error("failed operation=%s error=%s", operation, type(exc).__name__)
        status, body, items = UPSTREAM, {"error": "upstream_error"}, []
    _log.info(
        "operation=%s provider=%s status=%s mails=%s ms=%s",
        operation,
        key,
        status,
        len(items),
        int((time.monotonic() - started) * 1000),
    )
    return JSONResponse(body, status_code=status)


def create_app() -> FastAPI:
    test_server = os.environ.get("MAIL_BRIDGE_TEST_SERVER", "").strip() or None
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app = FastAPI(title="mail-bridge", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Without FastAPI's echo of the input: it would hold the mail.
        del request, exc
        return JSONResponse({"error": "invalid_request"}, status_code=INVALID)

    def account(key: str, credentials: HTTPBasicCredentials | None) -> tuple[Provider, str, str]:
        found = provider(key, test_server)
        if found is None:
            raise BridgeError(INVALID, "unknown_provider")
        if credentials is None or not credentials.username or not credentials.password:
            raise BridgeError(AUTH, "auth_missing")
        return found, credentials.username, credentials.password

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/{key}/messages")
    def list_messages(
        key: str,
        *,
        credentials: Credentials,
        after: Annotated[str, Query(max_length=64)] = "",
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        since: Annotated[int, Query(ge=0, le=10**11)] = 0,
        folder: Folder = _DEFAULT_FOLDER,
    ) -> JSONResponse:
        def run() -> list[dict[str, Any]]:
            found, user, password = account(key, credentials)
            pointer = parse_id(after) if after else None
            if after and pointer is None:
                raise BridgeError(INVALID, "invalid_after")
            with Mailbox(found, user, password) as box:
                return service.list_messages(
                    box,
                    after=pointer,
                    limit=limit,
                    since=dt.datetime.fromtimestamp(since, dt.UTC),
                    invoice_folder=check_folder_name(folder),
                )

        return _answer("list", key, run)

    @app.get("/{key}/messages/{message_id}")
    def get_message(
        key: str, message_id: str, credentials: Credentials, folder: Folder = _DEFAULT_FOLDER
    ) -> JSONResponse:
        def run() -> list[dict[str, Any]]:
            found, user, password = account(key, credentials)
            mail_id = parse_id(message_id)
            if mail_id is None:
                raise BridgeError(NOT_FOUND, "not_found")
            with Mailbox(found, user, password) as box:
                if message_id == TEST_ID:
                    service.check(
                        box,
                        provider=found,
                        user=user,
                        password=password,
                        invoice_folder=check_folder_name(folder),
                    )
                    raise BridgeError(NOT_FOUND, "not_found")
                return [service.get_message(box, mail_id, check_folder_name(folder))]

        return _answer("get", key, run)

    def write(
        key: str,
        credentials: HTTPBasicCredentials | None,
        body: DraftBody,
        folder: str,
        *,
        draft: bool,
    ) -> JSONResponse:
        def run() -> list[dict[str, Any]]:
            found, user, password = account(key, credentials)
            # The address is the sender: it must be one, or no header is safe.
            if _ADDRESS.fullmatch(user) is None:
                raise BridgeError(INVALID, "user_not_an_address")
            mail = service.Draft(
                recipients=list(body.recipients),
                cc=list(body.cc),
                subject=body.subject,
                text=body.text,
                in_reply_to=body.in_reply_to,
            )
            with Mailbox(found, user, password) as box:
                return [
                    service.write(
                        box,
                        found,
                        user,
                        password,
                        mail,
                        invoice_folder=check_folder_name(folder),
                        as_draft=draft,
                    )
                ]

        return _answer("draft" if draft else "send", key, run)

    @app.post("/{key}/send")
    def send(
        key: str, body: DraftBody, credentials: Credentials, folder: Folder = _DEFAULT_FOLDER
    ) -> JSONResponse:
        return write(key, credentials, body, folder, draft=False)

    @app.post("/{key}/drafts")
    def drafts(
        key: str, body: DraftBody, credentials: Credentials, folder: Folder = _DEFAULT_FOLDER
    ) -> JSONResponse:
        return write(key, credentials, body, folder, draft=True)

    return app
