"""Tables of the knowledge module. All of them live in the Postgres schema "knowledge".

The index mirrors the sources: a sync run replaces a document with its chunks and embeddings in
one transaction, and removes what the source no longer has or no longer shares.
"""

import datetime as dt
import uuid

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "knowledge"


class KnowledgeBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class Document(KnowledgeBase):
    """One document of a source with the access tags of all its chunks.

    Visible if `public`, or if the reader's roles overlap `roles` and the reader's areas overlap
    `areas`. `version` tells whether the source changed (a content hash or a change time).
    """

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("source", "external_id"),
        CheckConstraint(r"source ~ '^[a-z_]+$'", name="source_format"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(512))
    title: Mapped[str] = mapped_column(String(300))
    version: Mapped[str] = mapped_column(String(128))
    public: Mapped[bool] = mapped_column(Boolean)
    roles: Mapped[list[str]] = mapped_column(ARRAY(String(32)))
    areas: Mapped[list[str]] = mapped_column(ARRAY(String(32)))
    synced_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Chunk(KnowledgeBase):
    """A section of a document. `search` is the German full-text vector of heading and text."""

    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "position"),
        Index("ix_chunks_search", "search", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    search: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('german'::regconfig, heading || ' ' || content)", persisted=True),
    )


class ChunkEmbedding(KnowledgeBase):
    """One embedding per chunk and model, so models can be compared and switched.

    No fixed dimension and no approximate index: the corpus is small, and exact search keeps
    every row that passes the access filter (pgvector README, "Filtering").
    """

    __tablename__ = "chunk_embeddings"

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(128), primary_key=True)
    embedding: Mapped[list[float]] = mapped_column(VECTOR())


class SyncState(KnowledgeBase):
    """The state of one source. `code` names the last error, never content."""

    __tablename__ = "sync_state"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    cursor: Mapped[str | None] = mapped_column(String(128))
    last_run_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    code: Mapped[str | None] = mapped_column(String(64))
    # What the last run changed (dashboard); None if it stopped before reading the source.
    last_updated: Mapped[int | None] = mapped_column(Integer)
    last_deleted: Mapped[int | None] = mapped_column(Integer)
    last_failed: Mapped[int | None] = mapped_column(Integer)
