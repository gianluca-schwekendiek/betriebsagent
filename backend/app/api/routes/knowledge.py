"""The knowledge page (decision 0047): documents by the rights of the reader, editable articles.

What a person may see is decided in the queries of the knowledge module, as in the search. The
sync status for management stays in the dashboard routes.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Final

from fastapi import APIRouter, HTTPException, Query, status

from app.api.routes.work import _names
from app.api.schemas import (
    AccessResponse,
    ArticleAccessRequest,
    ArticleArchiveRequest,
    ArticleChangeResponse,
    ArticleCreateRequest,
    ArticleEditRequest,
    ArticleResponse,
    ArticleRevertRequest,
    KnowledgeDocumentDetailResponse,
    KnowledgeDocumentResponse,
    KnowledgeListResponse,
    KnowledgeOverviewResponse,
    KnowledgeSectionResponse,
)
from app.api.security import CurrentUser, StateDep, WritingUser
from app.api.state import AppState
from app.auth.interface import UserInfo
from app.knowledge.interface import (
    ARTICLE_SOURCE,
    AccessTags,
    ArticleConflictError,
    ArticleForbiddenError,
    ArticleInfo,
    ArticleNotFoundError,
    DocumentSummary,
    Editor,
    InvalidArticleError,
    Reader,
    checked_access,
    may_edit_text,
    may_manage,
)

router = APIRouter(tags=["knowledge"])

# Missing and not visible look the same; the text says both (decision 0048).
_NOT_FOUND: Final = (
    "Dokument nicht gefunden: Es ist nicht mehr verfügbar, oder dir fehlt die Berechtigung."
)
_FORBIDDEN: Final = "Keine Berechtigung für diese Änderung."
_CONFLICT: Final = "Der Artikel wurde inzwischen geändert. Bitte die Seite neu laden."
_MAX_QUERY: Final = 200


def _editor(user: UserInfo) -> Editor:
    """Only from the session, never from data sent by the client."""
    return Editor(user_id=user.id, roles=tuple(user.roles), areas=tuple(user.areas))


def _reader(user: UserInfo) -> Reader:
    return _editor(user).reader


def _access(tags: AccessTags) -> AccessResponse:
    return AccessResponse(public=tags.public, roles=list(tags.roles), areas=list(tags.areas))


def _document(summary: DocumentSummary, editor: Editor) -> KnowledgeDocumentResponse:
    editable = summary.source == ARTICLE_SOURCE and may_edit_text(editor, summary.access)
    return KnowledgeDocumentResponse(
        source=summary.source,
        external_id=summary.external_id,
        title=summary.title,
        access=_access(summary.access),
        synced_at=summary.synced_at,
        editable=editable,
    )


async def _article(state: AppState, info: ArticleInfo, editor: Editor) -> ArticleResponse:
    history = await state.articles.history(info.id, editor.reader)
    names = await _names(state, [info.updated_by, *(c.changed_by for c in history)])
    return ArticleResponse(
        id=info.id,
        kind=info.kind,
        title=info.title,
        text=info.text,
        access=_access(info.access),
        version=info.version,
        updated_at=info.updated_at,
        updated_by_name=names.get(info.updated_by),
        may_edit_text=may_edit_text(editor, info.access),
        may_manage=may_manage(editor),
        history=[
            ArticleChangeResponse(
                version=c.version,
                action=c.action,
                title=c.title,
                text=c.text,
                access=_access(c.access),
                changed_at=c.changed_at,
                changed_by_name=names.get(c.changed_by),
            )
            for c in history
        ],
    )


@router.get("/knowledge/documents")
async def list_documents(
    state: StateDep,
    user: CurrentUser,
    q: Annotated[str, Query(max_length=_MAX_QUERY)] = "",
    source: Annotated[str | None, Query(max_length=32)] = None,
) -> KnowledgeListResponse:
    editor = _editor(user)
    documents = await state.knowledge.documents(editor.reader, query=q, source=source)
    overview = await state.knowledge.overview(editor.reader)
    return KnowledgeListResponse(
        overview=KnowledgeOverviewResponse(
            public=overview.public,
            support=overview.support,
            finance=overview.finance,
            management_only=overview.management_only,
            total=overview.total,
        ),
        documents=[_document(d, editor) for d in documents],
        may_create=may_manage(editor),
    )


@router.get("/knowledge/documents/{source}/{external_id:path}")
async def get_document(
    source: str, external_id: str, state: StateDep, user: CurrentUser
) -> KnowledgeDocumentDetailResponse:
    editor = _editor(user)
    view = await state.knowledge.document(editor.reader, source, external_id)
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    article = None
    if source == ARTICLE_SOURCE:
        try:
            info = await state.articles.get(uuid.UUID(external_id), editor.reader)
        except ValueError, ArticleNotFoundError:
            # Archived or changed since the last run of the index.
            raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None
        article = await _article(state, info, editor)
    return KnowledgeDocumentDetailResponse(
        document=_document(view.summary, editor),
        sections=[
            KnowledgeSectionResponse(heading=s.heading, content=s.content) for s in view.sections
        ],
        article=article,
    )


async def _changed(
    state: AppState, editor: Editor, change: Callable[[], Awaitable[ArticleInfo]]
) -> ArticleResponse:
    """Runs a change, indexes the article at once and answers with its new state."""
    try:
        info = await change()
    except ArticleNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None
    except ArticleForbiddenError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _FORBIDDEN) from None
    except ArticleConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, _CONFLICT) from None
    except InvalidArticleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    await state.knowledge.refresh(state.article_source, str(info.id))
    return await _article(state, info, editor)


@router.post("/knowledge/articles")
async def create_article(
    body: ArticleCreateRequest, state: StateDep, user: WritingUser
) -> ArticleResponse:
    editor = _editor(user)

    async def change() -> ArticleInfo:
        access = checked_access(public=body.public, roles=body.roles, areas=body.areas)
        return await state.articles.create(editor, body.title, body.text, access, body.kind)

    return await _changed(state, editor, change)


@router.post("/knowledge/articles/{article_id}")
async def edit_article(
    article_id: uuid.UUID, body: ArticleEditRequest, state: StateDep, user: WritingUser
) -> ArticleResponse:
    editor = _editor(user)
    return await _changed(
        state,
        editor,
        lambda: state.articles.edit(
            editor, article_id, body.title, body.text, body.expected_version
        ),
    )


@router.post("/knowledge/articles/{article_id}/access")
async def change_access(
    article_id: uuid.UUID, body: ArticleAccessRequest, state: StateDep, user: WritingUser
) -> ArticleResponse:
    editor = _editor(user)

    async def change() -> ArticleInfo:
        access = checked_access(public=body.public, roles=body.roles, areas=body.areas)
        return await state.articles.change_access(editor, article_id, access, body.expected_version)

    return await _changed(state, editor, change)


@router.post("/knowledge/articles/{article_id}/revert")
async def revert_article(
    article_id: uuid.UUID, body: ArticleRevertRequest, state: StateDep, user: WritingUser
) -> ArticleResponse:
    editor = _editor(user)
    return await _changed(
        state,
        editor,
        lambda: state.articles.revert(editor, article_id, body.version, body.expected_version),
    )


@router.post("/knowledge/articles/{article_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_article(
    article_id: uuid.UUID, body: ArticleArchiveRequest, state: StateDep, user: WritingUser
) -> None:
    editor = _editor(user)
    try:
        info = await state.articles.archive(editor, article_id, body.expected_version)
    except ArticleNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None
    except ArticleForbiddenError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _FORBIDDEN) from None
    except ArticleConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, _CONFLICT) from None
    # Gone from the index at once.
    await state.knowledge.refresh(state.article_source, str(info.id))
