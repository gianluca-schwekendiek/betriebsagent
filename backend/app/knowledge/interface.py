"""Public interface of the knowledge module: sources, sync and search with access filter.

Other modules import from this module only via this file. The module calls no model: the
embedder comes from the agent module and is passed in by the API.
"""

from contextlib import AbstractAsyncContextManager

from app.connectors.interface import SystemReader, open_reader
from app.core.settings import Settings
from app.knowledge.files import ACCESS_FILE, FileSource
from app.knowledge.service import KnowledgeRuntime, KnowledgeService
from app.knowledge.tickets import TICKET_ACCESS, TicketSource
from app.knowledge.types import (
    AccessTags,
    Changes,
    Embedder,
    EmbedKind,
    KnowledgeError,
    KnowledgeSource,
    Reader,
    SearchHit,
    SourceDocument,
    SourceStatus,
    SyncReport,
)


def file_source(settings: Settings) -> FileSource:
    return FileSource(settings.knowledge_files_dir, settings.knowledge_max_file_bytes)


def ticket_source(settings: Settings) -> TicketSource:
    """Reads the ticket history through the n8n pipeline, read-only."""

    def reader() -> AbstractAsyncContextManager[SystemReader]:
        return open_reader(settings)

    return TicketSource(reader)


__all__ = [
    "ACCESS_FILE",
    "TICKET_ACCESS",
    "AccessTags",
    "Changes",
    "EmbedKind",
    "Embedder",
    "FileSource",
    "KnowledgeError",
    "KnowledgeRuntime",
    "KnowledgeService",
    "KnowledgeSource",
    "Reader",
    "SearchHit",
    "SourceDocument",
    "SourceStatus",
    "SyncReport",
    "TicketSource",
    "file_source",
    "ticket_source",
]
