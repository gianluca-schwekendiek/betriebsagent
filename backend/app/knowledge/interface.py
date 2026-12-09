"""Public interface of the knowledge module: sources, sync and search with access filter.

Other modules import from this module only via this file. The module calls no model: the
embedder comes from the agent module and is passed in by the API.
"""

from contextlib import AbstractAsyncContextManager

from app.connectors.interface import SystemReader, open_reader
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.articles import (
    ACCESS_AREAS,
    ACCESS_ROLES,
    ARTICLE_SOURCE,
    ArticleRecords,
    ArticleSource,
    article_changes_by,
    checked_access,
    delete_expired_articles,
    may_edit_text,
    may_manage,
)
from app.knowledge.files import ACCESS_FILE, FileSource
from app.knowledge.mails import MAIL_ACCESS, MAIL_SOURCES, MailSource
from app.knowledge.service import KnowledgeRuntime, KnowledgeService
from app.knowledge.tickets import (
    TICKET_ACCESS,
    TICKET_SOURCE,
    TICKET_SOURCES,
    TICKET_SYSTEM,
    AvailableSystems,
    TicketSource,
)
from app.knowledge.types import (
    AccessTags,
    ArticleChange,
    ArticleConflictError,
    ArticleError,
    ArticleForbiddenError,
    ArticleInfo,
    ArticleNotFoundError,
    Changes,
    DocumentSection,
    DocumentSummary,
    DocumentView,
    Editor,
    Embedder,
    EmbedKind,
    InvalidArticleError,
    KnowledgeError,
    KnowledgeOverview,
    KnowledgeSource,
    Reader,
    SearchHit,
    SourceDocument,
    SourceStatus,
    SyncReport,
)


def file_source(settings: Settings) -> FileSource:
    return FileSource(settings.knowledge_files_dir, settings.knowledge_max_file_bytes)


def ticket_source(
    settings: Settings, system: str = TICKET_SYSTEM, available: AvailableSystems | None = None
) -> TicketSource:
    """Reads the ticket history of one ticket system through its n8n pipeline, read-only.
    `available` names the systems that are set up now (see TicketSource)."""

    def reader() -> AbstractAsyncContextManager[SystemReader]:
        return open_reader(settings)

    return TicketSource(reader, system, available)


def mail_source(
    settings: Settings, system: str, available: AvailableSystems | None = None
) -> MailSource:
    """Reads the received mails of one mailbox through its n8n pipeline, read-only (decision
    0060). `available` names the systems that are set up now (see MailSource)."""

    def reader() -> AbstractAsyncContextManager[SystemReader]:
        return open_reader(settings)

    return MailSource(reader, system, available)


def article_source(db: Database) -> ArticleSource:
    """Articles written in the interface (decision 0047)."""
    return ArticleSource(db)


__all__ = [
    "ACCESS_AREAS",
    "ACCESS_FILE",
    "ACCESS_ROLES",
    "ARTICLE_SOURCE",
    "MAIL_ACCESS",
    "MAIL_SOURCES",
    "TICKET_ACCESS",
    "TICKET_SOURCE",
    "TICKET_SOURCES",
    "AccessTags",
    "ArticleChange",
    "ArticleConflictError",
    "ArticleError",
    "ArticleForbiddenError",
    "ArticleInfo",
    "ArticleNotFoundError",
    "ArticleRecords",
    "ArticleSource",
    "Changes",
    "DocumentSection",
    "DocumentSummary",
    "DocumentView",
    "Editor",
    "EmbedKind",
    "Embedder",
    "FileSource",
    "InvalidArticleError",
    "KnowledgeError",
    "KnowledgeOverview",
    "KnowledgeRuntime",
    "KnowledgeService",
    "KnowledgeSource",
    "MailSource",
    "Reader",
    "SearchHit",
    "SourceDocument",
    "SourceStatus",
    "SyncReport",
    "TicketSource",
    "article_changes_by",
    "article_source",
    "checked_access",
    "delete_expired_articles",
    "file_source",
    "mail_source",
    "may_edit_text",
    "may_manage",
    "ticket_source",
]
