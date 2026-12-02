"""Embedding benchmark (milestone 4): German questions with expected sources, per model.

Measures how often an expected source is among the first hits, by vectors alone and by the hybrid
search, how long the queries take and what they cost. The full benchmark with stored runs and a
dashboard follows in milestone 8.
"""

import json
import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol

from app.agent.interface import AgentStep, EmbedKind
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.interface import KnowledgeService, Reader, SearchHit

# Sees every example document and the ticket history.
BENCHMARK_READER: Final = Reader(roles=("management",), areas=("finance", "support"))
_TOP: Final = 3


class BenchmarkEmbedder(Protocol):
    @property
    def model(self) -> str: ...

    async def embed(
        self, texts: Sequence[str], kind: EmbedKind, record: Any = None
    ) -> list[list[float]]: ...


@dataclass(frozen=True, slots=True)
class Question:
    text: str
    expected: tuple[str, ...]  # "source:external_id", any of them counts


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelReport:
    model: str
    questions: int
    indexed_chunks: int
    index_seconds: float
    hit1_vector: int
    hit3_vector: int
    hit3_hybrid: int
    query_ms_median: float
    query_ms_p95: float
    input_tokens: int | None
    cost_usd: Decimal | None
    misses: tuple[str, ...]


def load_questions(path: Path) -> list[Question]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [Question(item["question"], tuple(item["expected"])) for item in raw["questions"]]


@dataclass
class _Measured:
    """Embeds each query once, times it and sums tokens and costs of the reported steps."""

    embedder: BenchmarkEmbedder
    cache: dict[str, list[float]] = field(default_factory=dict)
    query_ms: list[float] = field(default_factory=list)
    steps: list[AgentStep] = field(default_factory=list)

    @property
    def model(self) -> str:
        return self.embedder.model

    async def _record(self, step: AgentStep) -> None:
        self.steps.append(step)

    async def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]:
        missing = [text for text in texts if text not in self.cache]
        if missing:
            started = time.monotonic()
            vectors = await self.embedder.embed(missing, kind, self._record)
            self.query_ms.append((time.monotonic() - started) * 1000)
            self.cache.update(zip(missing, vectors, strict=True))
        return [self.cache[text] for text in texts]


def _keys(hits: Sequence[SearchHit]) -> list[str]:
    return [f"{hit.source}:{hit.external_id}" for hit in hits]


def _p95(values: Sequence[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, round(0.95 * len(ordered)) - 1)] if ordered else 0.0


async def run(
    db: Database, settings: Settings, embedder: BenchmarkEmbedder, questions: Sequence[Question]
) -> ModelReport:
    """Adds missing embeddings of the model, then asks every question twice."""
    service = KnowledgeService(db, settings, embedder)
    started = time.monotonic()
    indexed = await service.embed_missing()
    index_seconds = time.monotonic() - started
    measured = _Measured(embedder)
    hit1 = hit3 = hybrid3 = 0
    misses: list[str] = []
    for question in questions:
        vector_hits = _keys(
            await service.search(question.text, BENCHMARK_READER, measured, use_keyword=False)
        )
        hybrid_hits = _keys(await service.search(question.text, BENCHMARK_READER, measured))
        expected = set(question.expected)
        hit1 += bool(expected & set(vector_hits[:1]))
        hit3 += bool(expected & set(vector_hits[:_TOP]))
        found = bool(expected & set(hybrid_hits[:_TOP]))
        hybrid3 += found
        if not found:
            misses.append(question.text)
    tokens = [step.input_tokens for step in measured.steps]
    costs = [step.cost_usd for step in measured.steps]
    return ModelReport(
        model=embedder.model,
        questions=len(questions),
        indexed_chunks=indexed,
        index_seconds=round(index_seconds, 1),
        hit1_vector=hit1,
        hit3_vector=hit3,
        hit3_hybrid=hybrid3,
        query_ms_median=round(statistics.median(measured.query_ms), 1)
        if measured.query_ms
        else 0.0,
        query_ms_p95=round(_p95(measured.query_ms), 1),
        # Unknown stays unknown: a single missing value makes the sum unknown.
        input_tokens=None if not tokens or None in tokens else sum(t for t in tokens if t),
        cost_usd=None if not costs or None in costs else sum((c for c in costs if c), Decimal(0)),
        misses=tuple(misses),
    )
