"""Embedding benchmark with the scripted embedder against the example documents."""

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from app.agent.interface import AgentStep, EmbedKind, ScriptedEmbedder
from app.benchmark.embeddings import load_questions, run
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.interface import FileSource, KnowledgeService
from app.knowledge.models import ChunkEmbedding

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parents[3]
QUESTIONS = ROOT / "data" / "benchmark" / "wissen.json"


class CostlyEmbedder(ScriptedEmbedder):
    """Reports tokens and costs like a cloud model; `unknown` leaves the cost of one call open."""

    def __init__(self, *, unknown: bool = False) -> None:
        self.unknown = unknown
        self.calls = 0

    @property
    def model(self) -> str:
        return "test-costly"

    async def embed(
        self, texts: Sequence[str], kind: EmbedKind, record: Any = None
    ) -> list[list[float]]:
        self.calls += 1
        if record is not None:
            cost = None if self.unknown and self.calls == 2 else Decimal("0.0001")
            await record(
                AgentStep(
                    kind="model",
                    model=self.model,
                    code="ok",
                    duration_ms=1,
                    input_tokens=10,
                    cost_usd=cost,
                )
            )
        return await super().embed(texts, kind)


async def _synced(database: Database, migrated: Settings) -> None:
    await KnowledgeService(database, migrated, None).sync(
        FileSource(ROOT / "data" / "knowledge", 5_000_000)
    )


def test_the_question_set() -> None:
    questions = load_questions(QUESTIONS)
    assert len(questions) == 20
    assert all(
        q.expected and all(e.startswith(("files:", "tickets:")) for e in q.expected)
        for q in questions
    )


async def test_the_benchmark_counts_hits_and_each_query_once(
    database: Database, migrated: Settings
) -> None:
    await _synced(database, migrated)
    questions = load_questions(QUESTIONS)
    embedder = CostlyEmbedder()
    report = await run(database, migrated, embedder, questions)
    assert report.model == "test-costly"
    assert report.questions == 20
    assert report.indexed_chunks > 0
    assert 0 <= report.hit1_vector <= report.hit3_vector <= 20
    assert 0 <= report.hit3_hybrid <= 20
    assert len(report.misses) == 20 - report.hit3_hybrid
    # One embedding call per question: the hybrid search reuses the vector of the first search.
    assert (report.input_tokens, report.cost_usd) == (200, Decimal("0.0020"))

    # Embeddings exist only once per model, so a second run indexes nothing new.
    again = await run(database, migrated, CostlyEmbedder(unknown=True), questions)
    assert again.indexed_chunks == 0
    assert again.cost_usd is None


async def test_benchmark_embeddings_can_be_removed(database: Database, migrated: Settings) -> None:
    await _synced(database, migrated)
    service = KnowledgeService(database, migrated, ScriptedEmbedder())
    indexed = await service.embed_missing()
    assert await service.drop_embeddings("scripted-words") == indexed
    async with database.transaction() as s:
        assert (await s.execute(select(func.count()).select_from(ChunkEmbedding))).scalar_one() == 0
