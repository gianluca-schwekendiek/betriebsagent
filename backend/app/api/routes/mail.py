"""The page Mail (decision 0060): mails of the index, mail templates, and three ways to a mail
of the agent: an answer on request, a new mail from the form, or one the agent writes. Every
mail goes out only after its approval (`send_mail`, decided by management)."""

import uuid
from typing import Annotated, Final

from fastapi import APIRouter, Header, HTTPException, status

from app.api.routes.work import _case
from app.api.schemas import (
    CaseResponse,
    MailDraftRequest,
    MailEntryResponse,
    MailNewRequest,
    MailTemplateResponse,
)
from app.api.security import CurrentUser, StateDep, WritingUser
from app.approvals.interface import InvalidActionError
from app.auth.interface import UserInfo
from app.knowledge.interface import MAIL_SOURCES, Editor, Reader
from app.workflows.interface import (
    CaseConflictError,
    CaseInfo,
    InvalidRequestTextError,
    MailboxNotAvailableError,
    MailNotFoundError,
)

router = APIRouter(tags=["mail"])

_SYSTEMS: Final = {source: system for system, source in MAIL_SOURCES.items()}
_NOT_FOUND: Final = "Diese Mail gibt es nicht oder nicht mehr."
_NOT_AVAILABLE: Final = "Das Postfach ist gerade nicht erreichbar."
_INVALID: Final = "Die Angaben der Mail sind ungültig."


def _reader(user: UserInfo) -> Reader:
    return Editor(user_id=user.id, roles=tuple(user.roles), areas=tuple(user.areas)).reader


def _answer(info: CaseInfo, user: UserInfo) -> CaseResponse:
    return _case(info, {user.id: user.display_name})


@router.get("/mail/messages")
async def list_mails(state: StateDep, user: CurrentUser) -> list[MailEntryResponse]:
    """The mails of the index the person may see, newest first."""
    entries = await state.knowledge.mails(_reader(user))
    hits = await state.workflows.mail.limit_hits(
        [
            (_SYSTEMS[e.source], e.external_id, e.sender, e.received)
            for e in entries
            if e.source in _SYSTEMS
        ]
    )
    return [
        MailEntryResponse(
            source=e.source,
            external_id=e.external_id,
            subject=e.subject,
            sender=e.sender,
            recipients=list(e.recipients),
            cc=list(e.cc),
            received=e.received,
            thread=e.thread,
            text=e.text,
            sender_limit_reached=(_SYSTEMS.get(e.source), e.external_id) in hits,
        )
        for e in entries
    ]


@router.get("/mail/templates")
async def list_templates(state: StateDep, user: CurrentUser) -> list[MailTemplateResponse]:
    """Knowledge articles of the kind mail template, for the form."""
    templates = await state.articles.templates(_reader(user))
    return [MailTemplateResponse(id=t.id, title=t.title, text=t.text) for t in templates]


@router.post("/mail/messages/{source}/{external_id}/reply")
async def reply(
    source: str,
    external_id: str,
    state: StateDep,
    user: WritingUser,
    x_request_id: Annotated[uuid.UUID, Header()],
) -> CaseResponse:
    """`Antwort entwerfen`: the agent drafts an answer; the approval follows in the case."""
    # Only a mail the person may see in the index.
    system = _SYSTEMS.get(source)
    visible = {(e.source, e.external_id) for e in await state.knowledge.mails(_reader(user))}
    if system is None or (source, external_id) not in visible:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    try:
        info = await state.workflows.mail.reply(user.id, x_request_id, system, external_id)
    except MailNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None
    except MailboxNotAvailableError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _NOT_AVAILABLE) from None
    except CaseConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Anfrage-ID schon vergeben.") from None
    state.workflows.wake()
    return _answer(info, user)


@router.post("/mail/new")
async def write(
    body: MailNewRequest,
    state: StateDep,
    user: WritingUser,
    x_request_id: Annotated[uuid.UUID, Header()],
) -> CaseResponse:
    """A new mail from the form, without a model: its approval waits at once."""
    args: dict[str, object] = {
        "recipients": body.recipients,
        "cc": body.cc,
        "subject": body.subject,
        "text": body.text,
    }
    try:
        info = await state.workflows.mail.write(user.id, x_request_id, args)
    except InvalidActionError, InvalidRequestTextError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _INVALID) from None
    except CaseConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Anfrage-ID schon vergeben.") from None
    return _answer(info, user)


@router.post("/mail/draft")
async def draft(
    body: MailDraftRequest,
    state: StateDep,
    user: WritingUser,
    x_request_id: Annotated[uuid.UUID, Header()],
) -> CaseResponse:
    """A new mail the agent writes from a short description; its approval follows."""
    try:
        info = await state.workflows.mail.draft(user.id, x_request_id, body.recipients, body.wish)
    except InvalidRequestTextError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _INVALID) from None
    except CaseConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Anfrage-ID schon vergeben.") from None
    state.workflows.wake()
    return _answer(info, user)
