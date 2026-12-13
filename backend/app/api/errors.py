"""Translates errors of the modules into HTTP responses without internal details."""

from typing import Final

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.agent.interface import ModelNotSelectableError
from app.approvals.interface import (
    ApprovalConflictError,
    ApprovalNotFoundError,
    InvalidActionError,
    NotAllowedError,
)
from app.channels.interface import (
    AccountNotActiveError,
    ConversationBusyError,
    ConversationNotFoundError,
    InvalidMessageError,
    MessageConflictError,
)
from app.knowledge.interface import ArticleLimitReachedError
from app.privacy.interface import AccountNotAvailableError
from app.workflows.interface import (
    CaseConflictError,
    CaseNotFoundError,
    DailyLimitReachedError,
    InvalidInvoiceFileError,
    InvalidRequestTextError,
)

# The daily limits of a person (decision 0064).
_DAILY_LIMITS: Final[dict[str, str]] = {
    "person": (
        "Deine Tagesgrenze für Anfragen an die KI ist erreicht. Ab Mitternacht geht es wieder."
    ),
    "uploads": (
        "Deine Tagesgrenze für hochgeladene Rechnungen ist erreicht. Ab Mitternacht geht es wieder."
    ),
}

_CONFLICTS: Final[dict[str, str]] = {
    "outdated": "Der Vorschlag hat sich geändert. Bitte die Seite neu laden.",
    "expired": "Die Anfrage ist abgelaufen.",
    "approved": "Die Anfrage wurde schon freigegeben.",
    "rejected": "Die Anfrage wurde schon abgelehnt.",
    "cancelled": "Die Anfrage wurde zurückgezogen.",
    "unknown_action_version": "Die Anfrage passt nicht mehr zur Version der Anwendung.",
    "not_unknown": "Für diese Ausführung gibt es nichts zu klären.",
    "already_resolved": "Das Ergebnis wurde schon geklärt.",
    "too_early": "Die Aktion kann noch laufen. Bitte später im Zielsystem prüfen.",
}
_DEFAULT_CONFLICT: Final = "Die Aktion ist gerade nicht möglich."


def _response(status_code: int, detail: str, **extra: object) -> JSONResponse:
    return JSONResponse({"detail": detail, **extra}, status_code=status_code)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        # FastAPI's own answer repeats every invalid input (`input`, `ctx`), passwords and
        # credentials of a connection included: here only where and why (decision 0061).
        detail = [
            {"type": e.get("type"), "loc": list(e.get("loc", ())), "msg": e.get("msg")}
            for e in error.errors()
        ]
        return JSONResponse({"detail": detail}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(ApprovalNotFoundError)
    @app.exception_handler(CaseNotFoundError)
    @app.exception_handler(ConversationNotFoundError)
    async def not_found(_: Request, __: Exception) -> JSONResponse:
        return _response(status.HTTP_404_NOT_FOUND, "Nicht gefunden.")

    @app.exception_handler(AccountNotAvailableError)
    @app.exception_handler(AccountNotActiveError)
    async def no_account(_: Request, __: Exception) -> JSONResponse:
        return _response(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet.")

    @app.exception_handler(NotAllowedError)
    async def not_allowed(_: Request, __: NotAllowedError) -> JSONResponse:
        return _response(status.HTTP_403_FORBIDDEN, "Keine Berechtigung.")

    @app.exception_handler(ApprovalConflictError)
    async def conflict(_: Request, error: ApprovalConflictError) -> JSONResponse:
        detail = _CONFLICTS.get(error.code, _DEFAULT_CONFLICT)
        return _response(status.HTTP_409_CONFLICT, detail, code=error.code)

    @app.exception_handler(CaseConflictError)
    async def case_conflict(_: Request, __: CaseConflictError) -> JSONResponse:
        detail = "Diese Anfrage wurde schon mit einem anderen Text gesendet."
        return _response(status.HTTP_409_CONFLICT, detail)

    @app.exception_handler(InvalidActionError)
    async def invalid_action(_: Request, error: InvalidActionError) -> JSONResponse:
        fields = ", ".join(error.fields)
        detail = f"Ungültige Angaben: {fields}."
        if error.fields == ("system",):
            # An approval keeps its ticket system; it may be decided while that one is set up.
            detail = "Das Ticketsystem dieser Freigabe ist nicht angeschlossen."
        return _response(status.HTTP_422_UNPROCESSABLE_CONTENT, detail, fields=list(error.fields))

    @app.exception_handler(InvalidInvoiceFileError)
    async def invalid_file(_: Request, __: InvalidInvoiceFileError) -> JSONResponse:
        detail = "Nur PDF- oder XML-Dateien bis 5 MB."
        return _response(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)

    @app.exception_handler(DailyLimitReachedError)
    async def daily_limit(_: Request, error: DailyLimitReachedError) -> JSONResponse:
        return _response(status.HTTP_429_TOO_MANY_REQUESTS, _DAILY_LIMITS[error.kind])

    @app.exception_handler(ArticleLimitReachedError)
    async def article_limit(_: Request, __: ArticleLimitReachedError) -> JSONResponse:
        detail = (
            "Deine Tagesgrenze für gespeicherte Fassungen von Artikeln ist erreicht. "
            "Ab Mitternacht geht es wieder."
        )
        return _response(status.HTTP_429_TOO_MANY_REQUESTS, detail)

    @app.exception_handler(InvalidRequestTextError)
    async def invalid_text(_: Request, __: InvalidRequestTextError) -> JSONResponse:
        detail = "Der Text ist leer, zu lang oder enthält ungültige Zeichen."
        return _response(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)

    @app.exception_handler(ConversationBusyError)
    async def busy(_: Request, __: ConversationBusyError) -> JSONResponse:
        detail = "Die KI arbeitet noch an deiner letzten Nachricht. Bitte kurz warten."
        return _response(status.HTTP_409_CONFLICT, detail, code="busy")

    @app.exception_handler(MessageConflictError)
    async def message_conflict(_: Request, __: MessageConflictError) -> JSONResponse:
        detail = "Diese Nachricht wurde schon mit einem anderen Text gesendet."
        return _response(status.HTTP_409_CONFLICT, detail)

    @app.exception_handler(ModelNotSelectableError)
    async def model_not_selectable(_: Request, __: ModelNotSelectableError) -> JSONResponse:
        detail = "Dieses Modell kann nicht gewählt werden."
        return _response(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)

    @app.exception_handler(InvalidMessageError)
    async def invalid_message(_: Request, __: InvalidMessageError) -> JSONResponse:
        detail = "Der Text ist leer, zu lang oder enthält ungültige Zeichen."
        return _response(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)
