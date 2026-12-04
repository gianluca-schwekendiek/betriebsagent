"""Data types of the knowledge module (re-exported by app.knowledge.interface)."""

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
