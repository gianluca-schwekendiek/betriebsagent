"""Data types of the knowledge module (re-exported by app.knowledge.interface)."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

EmbedKind = Literal["document", "query"]


class KnowledgeError(Exception):
    """A source or the index failed. Names the reason, never content."""


@dataclass(frozen=True, slots=True, kw_only=True)
class AccessTags:
    """Who may read a document: everyone if public, otherwise roles and areas must both overlap."""

    public: bool
    roles: tuple[str, ...]
    areas: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Reader:
    """The person who searches. External readers (callers on the phone) see only public chunks."""

    roles: tuple[str, ...]
    areas: tuple[str, ...]
    external: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceDocument:
    """A document as the source delivers it. `text` uses Markdown headings (`#`) for sections."""

    external_id: str
    title: str
    version: str
    access: AccessTags
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Changes:
    """Changed or new documents since a cursor, and the cursor to store after processing them."""

    external_ids: tuple[str, ...]
    cursor: str | None


class KnowledgeSource(Protocol):
    """One source of the knowledge base (docs/PLAN.md, "Wissensdatenbank").

    `known` maps every indexed external ID of this source to its stored version.
    """

    @property
    def name(self) -> str: ...

    async def changes_since(self, cursor: str | None, known: Mapping[str, str]) -> Changes: ...

    async def fetch(self, external_id: str) -> SourceDocument | None:
        """None if the document is gone or no longer shared."""
        ...

    async def deletions_since(self, cursor: str | None, known: Mapping[str, str]) -> list[str]: ...


class Embedder(Protocol):
    """Turns texts into vectors. Implemented by the agent module, the only one that calls models."""

    @property
    def model(self) -> str: ...

    async def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchHit:
    """A chunk the reader may see, with what a source reference needs."""

    chunk_id: str
    source: str
    external_id: str
    title: str
    heading: str
    content: str
    score: float


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncReport:
    """What one run of one source did; `code` is set if the run stopped early."""

    source: str
    updated: int = 0
    deleted: int = 0
    failed: int = 0
    code: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceStatus:
    """The state of one source for the dashboard: last run, error code and counts, no content.

    `updated`, `deleted` and `failed` describe the last run; None if it stopped before reading.
    """

    source: str
    last_run_at: datetime | None
    last_success_at: datetime | None
    code: str | None
    documents: int
    updated: int | None
    deleted: int | None
    failed: int | None


# ----- documents and articles for the knowledge page (decision 0047) -----------------------

ArticleAction = Literal["create", "edit", "access", "revert", "archive"]


class ArticleError(Exception):
    """Base class of the errors of articles."""


class ArticleNotFoundError(ArticleError):
    """No such article, archived, or not visible to the person: deliberately the same."""


class ArticleForbiddenError(ArticleError):
    """The person sees the article but may not make this change."""


class ArticleConflictError(ArticleError):
    """Someone saved the article since the page showed it."""


class ArticleLimitReachedError(ArticleError):
    """The person saved as many versions today as the daily limit allows (decision 0064)."""


class InvalidArticleError(ArticleError):
    """Title, text or rights break a rule. The message is for the person."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Editor:
    """The person who changes an article, with the rights read for this request."""

    user_id: uuid.UUID
    roles: tuple[str, ...]
    areas: tuple[str, ...]

    @property
    def reader(self) -> Reader:
        return Reader(roles=self.roles, areas=self.areas)


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentSummary:
    """A document of any source as the list shows it, without its text."""

    source: str
    external_id: str
    title: str
    access: AccessTags
    synced_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class MailEntry:
    """A mail of the index for the page Mail (decision 0060)."""

    source: str
    external_id: str
    subject: str
    sender: str
    recipients: tuple[str, ...]
    cc: tuple[str, ...]
    received: str
    thread: str
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentSection:
    heading: str
    content: str


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentView:
    """A document with its indexed text, in the order of its sections."""

    summary: DocumentSummary
    sections: tuple[DocumentSection, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class KnowledgeOverview:
    """Documents the reader sees, counted by who may read them; one may count in several."""

    public: int
    support: int
    finance: int
    management_only: int
    total: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ArticleInfo:
    """The current state of an article."""

    id: uuid.UUID
    title: str
    text: str
    access: AccessTags
    version: int
    updated_by: uuid.UUID
    updated_at: datetime
    # `article` or `mail_template` (decision 0060).
    kind: str = "article"


@dataclass(frozen=True, slots=True, kw_only=True)
class ArticleChange:
    """One saved state of an article, for the history and for going back to it."""

    version: int
    action: ArticleAction
    title: str
    text: str
    access: AccessTags
    changed_by: uuid.UUID
    changed_at: datetime
