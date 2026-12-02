"""Public interface of the knowledge module: sources, sync and search with access filter.

Other modules import from this module only via this file. The module calls no model: the
embedder comes from the agent module and is passed in by the API.
"""

from app.core.settings import Settings
from app.knowledge.files import ACCESS_FILE, FileSource
from app.knowledge.service import KnowledgeRuntime, KnowledgeService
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
    SyncReport,
)


def file_source(settings: Settings) -> FileSource:
    return FileSource(settings.knowledge_files_dir, settings.knowledge_max_file_bytes)


__all__ = [
    "ACCESS_FILE",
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
    "SyncReport",
    "file_source",
]
