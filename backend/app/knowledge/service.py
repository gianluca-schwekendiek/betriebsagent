"""Sync, embeddings and search of the knowledge base.

The access filter is part of every search query, never a step afterwards (CLAUDE.md).
"""

import asyncio
import contextlib
import logging
import zlib
from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from typing import Final

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import bindparam, delete, func, select, text
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Boolean, Float, Integer, String

from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.chunking import split_sections
from app.knowledge.models import Chunk, ChunkEmbedding, Document, SyncState
from app.knowledge.types import (
    Embedder,
    KnowledgeError,
    KnowledgeSource,
    Reader,
    SearchHit,
    SourceDocument,
    SourceStatus,
    SyncReport,
)

log = logging.getLogger("app.knowledge")

# Fusion constant from the pgvector-python example (examples/hybrid_search/rrf.py).
_RRF_K: Final = 60

_ACCESS: Final = "(d.public OR (NOT :external AND d.roles && :roles AND d.areas && :areas))"

_SEARCH_TEMPLATE: Final = """
WITH semantic AS (
    SELECT c.id, e.embedding <=> :vector AS distance,
           RANK() OVER (ORDER BY e.embedding <=> :vector) AS rank
    FROM knowledge.chunk_embeddings e
    JOIN knowledge.chunks c ON c.id = e.chunk_id
    JOIN knowledge.documents d ON d.id = c.document_id
    WHERE :use_vector AND e.model = :model AND ACCESS_FILTER
    ORDER BY e.embedding <=> :vector
    LIMIT :candidates
),
keyword AS (
    SELECT c.id, RANK() OVER (ORDER BY ts_rank_cd(c.search, q) DESC) AS rank
    FROM knowledge.chunks c
    JOIN knowledge.documents d ON d.id = c.document_id,
         -- Any word may match (OR), the rank prefers chunks with more of them: a question
         -- rarely contains only words of one section.
         CAST(replace(plainto_tsquery('german', :query)::text, '&', '|') AS tsquery) q
    WHERE c.search @@ q AND ACCESS_FILTER
    ORDER BY ts_rank_cd(c.search, q) DESC
    LIMIT :candidates
),
fused AS (
    SELECT COALESCE(s.id, k.id) AS id,
           COALESCE(1.0 / (:k + s.rank), 0.0) + COALESCE(1.0 / (:k + k.rank), 0.0) AS score
    FROM (SELECT * FROM semantic WHERE distance <= :max_distance) s
    FULL OUTER JOIN keyword k ON s.id = k.id
)
SELECT c.id, d.source, d.external_id, d.title, c.heading, c.content, f.score
FROM fused f
JOIN knowledge.chunks c ON c.id = f.id
JOIN knowledge.documents d ON d.id = c.document_id
WHERE ACCESS_FILTER
ORDER BY f.score DESC, c.id
LIMIT :limit
"""

# Only the constant filter is inserted; every value is a bound parameter.
_SEARCH: Final = text(_SEARCH_TEMPLATE.replace("ACCESS_FILTER", _ACCESS)).bindparams(
    bindparam("vector", type_=VECTOR()),
    bindparam("use_vector", type_=Boolean()),
    bindparam("model", type_=String()),
    bindparam("external", type_=Boolean()),
    bindparam("roles", type_=ARRAY(String())),
    bindparam("areas", type_=ARRAY(String())),
    bindparam("query", type_=String()),
    bindparam("candidates", type_=Integer()),
    bindparam("max_distance", type_=Float()),
    bindparam("k", type_=Integer()),
    bindparam("limit", type_=Integer()),
)


def _lock_key(source: str) -> int:
    """A stable advisory lock key per source, so a CLI run and the API never sync together."""
    return zlib.crc32(f"knowledge:{source}".encode())


# One lock for all embedding runs, apart from the per-source keys (no colon after "knowledge").
EMBEDDING_LOCK_KEY: Final = zlib.crc32(b"knowledge-embeddings")


class KnowledgeService:
    def __init__(self, db: Database, settings: Settings, embedder: Embedder | None) -> None:
        self._db = db
        self._settings = settings
        self._embedder = embedder

    # ----- sync ---------------------------------------------------------------------

    @contextlib.asynccontextmanager
    async def _exclusive(self, source: str) -> AsyncIterator[bool]:
        async with self._db.engine.connect() as connection:
            key = _lock_key(source)
            locked = bool(await connection.scalar(select(func.pg_try_advisory_lock(key))))
            try:
                yield locked
            finally:
                if locked:
                    await connection.scalar(select(func.pg_advisory_unlock(key)))
                await connection.commit()

    async def _known(self, source: str) -> dict[str, str]:
        async with self._db.transaction() as s:
            rows = await s.execute(
                select(Document.external_id, Document.version).where(Document.source == source)
            )
            return {external_id: version for external_id, version in rows}  # noqa: C416

    async def _replace(self, source: str, document: SourceDocument) -> None:
        """Document, chunks and the removal of old embeddings in one transaction."""
        sections = split_sections(
            document.title, document.text, self._settings.knowledge_chunk_chars
        )
        async with self._db.transaction() as s:
            await s.execute(
                delete(Document).where(
                    Document.source == source, Document.external_id == document.external_id
                )
            )
            row = Document(
                source=source,
                external_id=document.external_id,
                title=document.title[:300],
                version=document.version,
                public=document.access.public,
                roles=list(document.access.roles),
                areas=list(document.access.areas),
            )
            s.add(row)
            await s.flush()
            s.add_all(
                Chunk(document_id=row.id, position=i, heading=part.heading, content=part.content)
                for i, part in enumerate(sections)
            )

    async def _remove(self, source: str, external_ids: Sequence[str]) -> None:
        if external_ids:
            async with self._db.transaction() as s:
                await s.execute(
                    delete(Document).where(
                        Document.source == source, Document.external_id.in_(external_ids)
                    )
                )

    async def _save_state(
        self, source: str, cursor: str | None, code: str | None, report: SyncReport | None = None
    ) -> None:
        async with self._db.transaction() as s:
            now: datetime = (await s.execute(select(func.now()))).scalar_one()
            values: dict[str, object] = {
                "cursor": cursor,
                "last_run_at": now,
                "code": code,
                "last_updated": report.updated if report else None,
                "last_deleted": report.deleted if report else None,
                "last_failed": report.failed if report else None,
            }
            if code is None:
                values["last_success_at"] = now
            statement = insert(SyncState).values(source=source, **values)
            await s.execute(statement.on_conflict_do_update(index_elements=["source"], set_=values))

    async def _cursor(self, source: str) -> str | None:
        async with self._db.transaction() as s:
            state = await s.get(SyncState, source)
            return state.cursor if state is not None else None

    async def sync(self, source: KnowledgeSource) -> SyncReport:
        """Updates changed documents and removes deleted ones. Safe to repeat after a crash."""
        name = source.name
        async with self._exclusive(name) as locked:
            if not locked:
                return SyncReport(source=name, code="busy")
            cursor = await self._cursor(name)
            known = await self._known(name)
            try:
                changes = await source.changes_since(cursor, known)
                gone = await source.deletions_since(cursor, known)
            except KnowledgeError as exc:
                log.error("knowledge sync failed source=%s error=%s", name, exc)
                await self._save_state(name, cursor, "source_error")
                return SyncReport(source=name, code="source_error")
            updated = failed = 0
            removed = list(gone)
            for external_id in changes.external_ids:
                try:
                    document = await source.fetch(external_id)
                except Exception as exc:  # one broken document must not stop the others
                    log.error("knowledge fetch failed source=%s error=%s", name, type(exc).__name__)
                    failed += 1
                    continue
                if document is None:
                    removed.append(external_id)
                    continue
                await self._replace(name, document)
                updated += 1
            await self._remove(name, removed)
            # With failures, the cursor stays, so the next run tries the same changes again.
            next_cursor = changes.cursor if failed == 0 else cursor
            report = SyncReport(source=name, updated=updated, deleted=len(removed), failed=failed)
            await self._save_state(name, next_cursor, "fetch_failed" if failed else None, report)
            return report

    async def source_status(self) -> list[SourceStatus]:
        """The state of every source that has run, with its number of documents (dashboard)."""
        documents = (
            select(Document.source, func.count().label("documents"))
            .group_by(Document.source)
            .subquery()
        )
        async with self._db.transaction() as s:
            rows = await s.execute(
                select(SyncState, func.coalesce(documents.c.documents, 0))
                .outerjoin(documents, documents.c.source == SyncState.source)
                .order_by(SyncState.source)
            )
            return [
                SourceStatus(
                    source=state.source,
                    last_run_at=state.last_run_at,
                    last_success_at=state.last_success_at,
                    code=state.code,
                    documents=int(count),
                    updated=state.last_updated,
                    deleted=state.last_deleted,
                    failed=state.last_failed,
                )
                for state, count in rows
            ]

    # ----- embeddings ---------------------------------------------------------------

    async def _missing(self, s: AsyncSession, model: str, limit: int) -> list[tuple[str, str]]:
        has_embedding = (
            select(ChunkEmbedding.chunk_id)
            .where(ChunkEmbedding.chunk_id == Chunk.id, ChunkEmbedding.model == model)
            .exists()
        )
        rows = await s.execute(
            select(Chunk.id, Chunk.heading, Chunk.content)
            .where(~has_embedding)
            .order_by(Chunk.id)
            .limit(limit)
        )
        return [(str(chunk_id), f"{heading}\n\n{content}") for chunk_id, heading, content in rows]

    @contextlib.asynccontextmanager
    async def _one_embedding_run(self) -> AsyncIterator[None]:
        """Waits while another run embeds, in any process.

        The background runs of all sources start together and would otherwise embed the same
        chunks and pay twice. The lock belongs to the transaction, so it ends with it, also on
        errors and cancellation.
        """
        async with self._db.engine.connect() as connection, connection.begin():
            await connection.execute(select(func.pg_advisory_xact_lock(EMBEDDING_LOCK_KEY)))
            yield

    async def embed_missing(self) -> int:
        """Adds embeddings of the current model where they are missing; returns their number.

        Also fills the index after a model change. Chunks without embeddings are still found by
        full-text search. One run at a time; a waiting run then finds only what is left.
        """
        if self._embedder is None:
            return 0
        model, done = self._embedder.model, 0
        async with self._one_embedding_run():
            while True:
                async with self._db.transaction() as s:
                    batch = await self._missing(s, model, self._settings.knowledge_embed_batch)
                if not batch:
                    return done
                vectors = await self._embedder.embed([content for _, content in batch], "document")
                if len(vectors) != len(batch):
                    raise KnowledgeError("embedder returned a wrong number of vectors")
                async with self._db.transaction() as s:
                    statement = insert(ChunkEmbedding).values(
                        [
                            {"chunk_id": chunk_id, "model": model, "embedding": vector}
                            for (chunk_id, _), vector in zip(batch, vectors, strict=True)
                        ]
                    )
                    # The chunk may have been replaced meanwhile: then its row is gone, and the
                    # foreign key fails the whole batch. A later run tries again.
                    await s.execute(statement.on_conflict_do_nothing())
                done += len(batch)

    async def chunk_count(self) -> int:
        async with self._db.transaction() as s:
            return int((await s.execute(select(func.count()).select_from(Chunk))).scalar_one())

    async def drop_embeddings(self, model: str) -> int:
        """Removes the embeddings of one model, for example after a benchmark."""
        async with self._db.transaction() as s:
            result = await s.execute(delete(ChunkEmbedding).where(ChunkEmbedding.model == model))
            return int(getattr(result, "rowcount", 0) or 0)

    # ----- search -------------------------------------------------------------------

    async def search(
        self,
        query: str,
        reader: Reader,
        embedder: Embedder | None = None,
        *,
        use_keyword: bool = True,
    ) -> list[SearchHit]:
        """Chunks the reader may see, best first. Empty if nothing fits.

        `embedder` replaces the service's embedder for this query, for example one that reports
        the call in the history of a case. It must use the same model. Without `use_keyword`,
        only the vectors count (for the benchmark).
        """
        embedder = embedder or self._embedder
        vector: list[float] | None = None
        if embedder is not None and query.strip():
            if embedder.model != (self._embedder.model if self._embedder else embedder.model):
                raise KnowledgeError("the query must use the model of the index")
            vector = (await embedder.embed([query], "query"))[0]
        settings = self._settings
        async with self._db.transaction() as s:
            rows = await s.execute(
                _SEARCH,
                {
                    # A vector of the right size is needed for the parameter, even if unused.
                    "vector": vector if vector is not None else [0.0],
                    "use_vector": vector is not None,
                    "model": embedder.model if embedder is not None else "",
                    "external": reader.external,
                    "roles": list(reader.roles),
                    "areas": list(reader.areas),
                    "query": query if use_keyword else "",
                    "candidates": settings.knowledge_search_candidates,
                    "max_distance": settings.knowledge_max_distance,
                    "k": _RRF_K,
                    "limit": settings.knowledge_search_limit,
                },
            )
            return [
                SearchHit(
                    chunk_id=str(chunk_id),
                    source=source,
                    external_id=external_id,
                    title=title,
                    heading=heading,
                    content=content,
                    score=float(score),
                )
                for chunk_id, source, external_id, title, heading, content, score in rows
            ]


class KnowledgeRuntime:
    """Syncs every source on its own interval and fills missing embeddings, in the API process."""

    def __init__(
        self, service: KnowledgeService, sources: Sequence[tuple[KnowledgeSource, float]]
    ) -> None:
        self._service = service
        self._sources = sources
        self._tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self._run_forever(source, minutes))
            for source, minutes in self._sources
        ]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks = []

    async def _run_forever(self, source: KnowledgeSource, minutes: float) -> None:
        while True:
            try:
                report = await self._service.sync(source)
                if report.code is None:
                    await self._service.embed_missing()
            except Exception as exc:  # try again in the next round
                log.error(
                    "knowledge run failed source=%s error=%s", source.name, type(exc).__name__
                )
            await asyncio.sleep(minutes * 60)
