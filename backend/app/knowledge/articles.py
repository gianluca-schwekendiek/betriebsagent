"""Articles written in the interface (decision 0047): rights, checks, the source and the history.

Who may see an article is part of every query, as in the search. Who may change it:
- the text: whoever sees it and belongs to its area; public articles only management;
- the rights, a new article and archiving: only management.
"""

import unicodedata
import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Final, Literal, cast

from sqlalchemy import Boolean, ColumnElement, String, and_, func, literal, or_, select, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.auth.interface import (
    AREA_FINANCE,
    AREA_SUPPORT,
    ROLE_ACCOUNTING,
    ROLE_EMPLOYEE,
    ROLE_MANAGEMENT,
)
from app.core.db import Database, day_start
from app.core.settings import Settings
from app.knowledge.models import Article, ArticleVersion
from app.knowledge.types import (
    AccessTags,
    ArticleAction,
    ArticleChange,
    ArticleConflictError,
    ArticleForbiddenError,
    ArticleInfo,
    ArticleLimitReachedError,
    ArticleNotFoundError,
    Changes,
    Editor,
    InvalidArticleError,
    Reader,
    SourceDocument,
)

ARTICLE_SOURCE: Final = "articles"
# The roles and areas a document may name, the same as in the access file of the files.
ACCESS_ROLES: Final = (ROLE_EMPLOYEE, ROLE_ACCOUNTING, ROLE_MANAGEMENT)
ACCESS_AREAS: Final = (AREA_SUPPORT, AREA_FINANCE)
_MAX_TITLE: Final = 300
# Characters a reader cannot see: control, format (zero-width, direction, tags), private,
# unassigned, surrogate, line and paragraph separators, and variation selectors. Refused when
# saving, so that nothing hidden reaches the page or the model (decision 0048).
_INVISIBLE_CATEGORIES: Final = frozenset({"Cc", "Cf", "Co", "Cn", "Cs", "Zl", "Zp"})
_INVISIBLE_RANGES: Final = ((0xFE00, 0xFE0F), (0xE0100, 0xE01EF))


# ----- rights --------------------------------------------------------------------------


# Decision 0060: an article is a normal article or a mail template.
ArticleKind = Literal["article", "mail_template"]
MAIL_TEMPLATE: Final = "mail_template"
TEMPLATE_PREFIX: Final = "Mailvorlage: "


def overlaps(
    column: InstrumentedAttribute[list[str]], values: Sequence[str]
) -> ColumnElement[bool]:
    return column.op("&&", return_type=Boolean)(literal(list(values), ARRAY(String())))


def visible_to(
    reader: Reader,
    public: InstrumentedAttribute[bool],
    roles: InstrumentedAttribute[list[str]],
    areas: InstrumentedAttribute[list[str]],
) -> ColumnElement[bool]:
    """The rights filter as part of the query, like `_ACCESS` of the search."""
    if reader.external:
        return public.is_(True)
    return or_(public.is_(True), and_(overlaps(roles, reader.roles), overlaps(areas, reader.areas)))


def may_read(reader: Reader, access: AccessTags) -> bool:
    """The rule of `visible_to`, for rights that are not stored yet."""
    if access.public:
        return True
    if reader.external:
        return False
    return bool(set(reader.roles) & set(access.roles)) and bool(
        set(reader.areas) & set(access.areas)
    )


def may_manage(editor: Editor) -> bool:
    """Rights, new articles, archiving and public articles."""
    return ROLE_MANAGEMENT in editor.roles


def may_edit_text(editor: Editor, access: AccessTags) -> bool:
    """Whoever sees a non-public article sees it through a role and an area of it."""
    if access.public:
        return may_manage(editor)
    return bool(set(editor.roles) & set(access.roles)) and bool(
        set(editor.areas) & set(access.areas)
    )


# ----- checks --------------------------------------------------------------------------


def _has_control(value: str, allowed: str = "") -> bool:
    return any(unicodedata.category(c) == "Cc" and c not in allowed for c in value)


def _check_visible(field: str, value: str, allowed: str = "") -> None:
    """Refuses the first character without a visible shape and says where it is."""
    for index, char in enumerate(value):
        code = ord(char)
        in_range = any(low <= code <= high for low, high in _INVISIBLE_RANGES)
        hidden = in_range or unicodedata.category(char) in _INVISIBLE_CATEGORIES
        if hidden and char not in allowed:
            place = f"U+{code:04X} an Stelle {index + 1}"
            msg = f"{field}: unsichtbares Zeichen {place}. Bitte entfernen."
            raise InvalidArticleError(msg)


def checked_title(title: str) -> str:
    value = title.strip()
    if not value or len(value) > _MAX_TITLE or _has_control(value):
        msg = f"Titel: eine Zeile mit 1 bis {_MAX_TITLE} Zeichen."
        raise InvalidArticleError(msg)
    _check_visible("Titel", value)
    return value


def checked_text(text: str, settings: Settings) -> str:
    value = text.strip()
    limit = settings.knowledge_article_max_chars
    if not value or len(value) > limit or _has_control(value, "\n\t\r"):
        msg = f"Text: 1 bis {limit} Zeichen Markdown."
        raise InvalidArticleError(msg)
    _check_visible("Text", value, "\n\t\r")
    return value.replace("\r\n", "\n")


def checked_access(*, public: bool, roles: Sequence[str], areas: Sequence[str]) -> AccessTags:
    """Public, or at least one role and one area; only the known ones."""
    if public:
        return AccessTags(public=True, roles=(), areas=())
    wanted_roles = tuple(r for r in ACCESS_ROLES if r in set(roles))
    wanted_areas = tuple(a for a in ACCESS_AREAS if a in set(areas))
    if set(roles) - set(ACCESS_ROLES) or set(areas) - set(ACCESS_AREAS):
        msg = "Rechte: unbekannte Rolle oder unbekannter Bereich."
        raise InvalidArticleError(msg)
    if not wanted_roles or not wanted_areas:
        msg = "Rechte: öffentlich, oder mindestens eine Rolle und ein Bereich."
        raise InvalidArticleError(msg)
    return AccessTags(public=False, roles=wanted_roles, areas=wanted_areas)


def _own_access(editor: Editor, access: AccessTags) -> AccessTags:
    """Checked rights that still let the editor see the article."""
    access = checked_access(public=access.public, roles=access.roles, areas=access.areas)
    if not may_read(editor.reader, access):
        msg = "Rechte: Danach könntest du den Artikel selbst nicht mehr sehen."
        raise InvalidArticleError(msg)
    return access


# ----- the source ----------------------------------------------------------------------


def _access(row: Article | ArticleVersion) -> AccessTags:
    return AccessTags(public=row.public, roles=tuple(row.roles), areas=tuple(row.areas))


def _article_id(external_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(external_id)
    except ValueError:
        return None


class ArticleSource:
    """The articles as a source of the index; archived ones are gone from it."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @property
    def name(self) -> str:
        return ARTICLE_SOURCE

    async def _versions(self) -> dict[str, str]:
        async with self._db.transaction() as s:
            rows = await s.execute(
                select(Article.id, Article.version).where(Article.archived.is_(False))
            )
            return {str(article_id): str(version) for article_id, version in rows}

    async def changes_since(self, cursor: str | None, known: Mapping[str, str]) -> Changes:
        current = await self._versions()
        changed = tuple(sorted(i for i, version in current.items() if known.get(i) != version))
        return Changes(external_ids=changed, cursor=cursor)

    async def deletions_since(self, cursor: str | None, known: Mapping[str, str]) -> list[str]:  # noqa: ARG002
        return sorted(set(known) - set(await self._versions()))

    async def fetch(self, external_id: str) -> SourceDocument | None:
        article_id = _article_id(external_id)
        if article_id is None:
            return None
        async with self._db.transaction() as s:
            row = await s.get(Article, article_id)
        if row is None or row.archived:
            return None
        return SourceDocument(
            external_id=external_id,
            # The agent finds templates by this prefix (decision 0060).
            title=f"{TEMPLATE_PREFIX}{row.title}" if row.kind == MAIL_TEMPLATE else row.title,
            version=str(row.version),
            access=_access(row),
            text=row.text,
        )


# ----- reading and changing ------------------------------------------------------------


def _info(row: Article) -> ArticleInfo:
    return ArticleInfo(
        id=row.id,
        title=row.title,
        text=row.text,
        access=_access(row),
        version=row.version,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
        kind=row.kind,
    )


def _change(row: ArticleVersion) -> ArticleChange:
    return ArticleChange(
        version=row.version,
        action=cast("ArticleAction", row.action),
        title=row.title,
        text=row.text,
        access=_access(row),
        changed_by=row.changed_by,
        changed_at=row.changed_at,
    )


def _snapshot(row: Article, action: ArticleAction, editor: Editor) -> ArticleVersion:
    return ArticleVersion(
        article_id=row.id,
        version=row.version,
        action=action,
        title=row.title,
        text=row.text,
        public=row.public,
        roles=list(row.roles),
        areas=list(row.areas),
        archived=row.archived,
        changed_by=editor.user_id,
    )


class ArticleRecords:
    """Reading and changing articles. The caller indexes a changed article afterwards."""

    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    async def _visible(
        self, s: AsyncSession, article_id: uuid.UUID, reader: Reader, *, lock: bool = False
    ) -> Article:
        query = select(Article).where(
            Article.id == article_id,
            Article.archived.is_(False),
            visible_to(reader, Article.public, Article.roles, Article.areas),
        )
        row = await s.scalar(query.with_for_update() if lock else query)
        if row is None:
            raise ArticleNotFoundError
        return row

    async def get(self, article_id: uuid.UUID, reader: Reader) -> ArticleInfo:
        async with self._db.transaction() as s:
            return _info(await self._visible(s, article_id, reader))

    async def history(self, article_id: uuid.UUID, reader: Reader) -> list[ArticleChange]:
        """The newest first; only for those who see the article now, and only versions whose own
        rights let them in: what was internal then stays internal."""
        async with self._db.transaction() as s:
            await self._visible(s, article_id, reader)
            rows = await s.scalars(
                select(ArticleVersion)
                .where(
                    ArticleVersion.article_id == article_id,
                    visible_to(
                        reader, ArticleVersion.public, ArticleVersion.roles, ArticleVersion.areas
                    ),
                )
                .order_by(ArticleVersion.version.desc())
            )
            return [_change(row) for row in rows]

    async def templates(self, reader: Reader) -> list[ArticleInfo]:
        """The mail templates the reader may see, by title (decision 0060)."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(Article)
                .where(
                    Article.kind == MAIL_TEMPLATE,
                    Article.archived.is_(False),
                    visible_to(reader, Article.public, Article.roles, Article.areas),
                )
                .order_by(Article.title)
            )
            return [_info(row) for row in rows]

    async def create(
        self,
        editor: Editor,
        title: str,
        text: str,
        access: AccessTags,
        kind: ArticleKind = "article",
    ) -> ArticleInfo:
        if not may_manage(editor):
            raise ArticleForbiddenError
        access = _own_access(editor, access)
        row = Article(
            kind=kind,
            title=checked_title(title),
            text=checked_text(text, self._settings),
            public=access.public,
            roles=list(access.roles),
            areas=list(access.areas),
            version=1,
            updated_by=editor.user_id,
        )
        async with self._db.transaction() as s:
            await self._within_limit(s, editor.user_id)
            s.add(row)
            await s.flush()
            s.add(_snapshot(row, "create", editor))
            await s.flush()
            await s.refresh(row)
            return _info(row)

    async def _within_limit(self, s: AsyncSession, user_id: uuid.UUID) -> None:
        """Every save is a version; a person may save as many per day as the limit allows
        (decision 0064). Raises ArticleLimitReachedError."""
        limit = self._settings.article_versions_per_person_day
        if limit is None:
            return
        await s.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"article-versions:{user_id}"},
        )
        count = await s.scalar(
            select(func.count())
            .select_from(ArticleVersion)
            .where(ArticleVersion.changed_by == user_id, ArticleVersion.changed_at >= day_start())
        )
        if (count or 0) >= limit:
            raise ArticleLimitReachedError

    async def _change_one(
        self,
        editor: Editor,
        article_id: uuid.UUID,
        expected_version: int,
        action: ArticleAction,
        values: Mapping[str, Any],
    ) -> ArticleInfo:
        async with self._db.transaction() as s:
            row = await self._visible(s, article_id, editor.reader, lock=True)
            allowed = (
                may_manage(editor)
                if action in {"access", "archive"}
                else may_edit_text(editor, _access(row))
            )
            if not allowed:
                raise ArticleForbiddenError
            if row.version != expected_version:
                raise ArticleConflictError
            await self._within_limit(s, editor.user_id)
            for name, value in values.items():
                setattr(row, name, value)
            row.version += 1
            row.updated_by = editor.user_id
            s.add(_snapshot(row, action, editor))
            await s.flush()
            await s.refresh(row)
            return _info(row)

    async def edit(
        self, editor: Editor, article_id: uuid.UUID, title: str, text: str, expected_version: int
    ) -> ArticleInfo:
        values = {"title": checked_title(title), "text": checked_text(text, self._settings)}
        return await self._change_one(editor, article_id, expected_version, "edit", values)

    async def change_access(
        self, editor: Editor, article_id: uuid.UUID, access: AccessTags, expected_version: int
    ) -> ArticleInfo:
        access = _own_access(editor, access)
        values = {"public": access.public, "roles": list(access.roles), "areas": list(access.areas)}
        return await self._change_one(editor, article_id, expected_version, "access", values)

    async def revert(
        self, editor: Editor, article_id: uuid.UUID, to_version: int, expected_version: int
    ) -> ArticleInfo:
        """Title and text of an earlier version as a new version; the rights stay. Only a version
        the editor may see."""
        async with self._db.transaction() as s:
            old = await s.scalar(
                select(ArticleVersion).where(
                    ArticleVersion.article_id == article_id,
                    ArticleVersion.version == to_version,
                    visible_to(
                        editor.reader,
                        ArticleVersion.public,
                        ArticleVersion.roles,
                        ArticleVersion.areas,
                    ),
                )
            )
        if old is None:
            raise ArticleNotFoundError
        values = {"title": old.title, "text": old.text}
        return await self._change_one(editor, article_id, expected_version, "revert", values)

    async def archive(
        self, editor: Editor, article_id: uuid.UUID, expected_version: int
    ) -> ArticleInfo:
        """Gone from the page and the index; the history stays."""
        return await self._change_one(
            editor, article_id, expected_version, "archive", {"archived": True}
        )


async def delete_expired_articles(db: Database, days: int) -> int:
    """Versions older than `days` go, the current one of each article stays; an archived
    article goes completely once it was archived `days` ago (decision 0049). The runtime role
    may not delete these rows itself: a function of the schema owner does it. Returns the
    number of deleted versions."""
    async with db.transaction() as s:
        statement = text("SELECT knowledge.delete_expired_articles(:days)")
        return int((await s.execute(statement, {"days": days})).scalar_one())


async def article_changes_by(db: Database, user_id: uuid.UUID) -> list[dict[str, Any]]:
    """The states of articles the person saved, for the export per person (privacy)."""
    async with db.transaction() as s:
        rows = await s.scalars(
            select(ArticleVersion)
            .where(ArticleVersion.changed_by == user_id)
            .order_by(ArticleVersion.changed_at, ArticleVersion.version)
        )
        return [
            {
                "article_id": str(row.article_id),
                "version": row.version,
                "action": row.action,
                "title": row.title,
                "text": row.text,
                "changed_at": row.changed_at.isoformat(),
            }
            for row in rows
        ]
