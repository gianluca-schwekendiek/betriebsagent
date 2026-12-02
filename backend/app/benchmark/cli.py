"""Embedding benchmark: `python -m app.benchmark.cli embeddings --embedder scripted|bedrock|local`.

- scripted: fixed test vectors, no model (for checks).
- bedrock: the configured Bedrock model. Calls the model and costs money; run it only after
  approval, inside the api container (the only one with the key).
- local: the local model in the benchmark container; downloads it once.

The knowledge base must be synced before (the API does it). Embeddings of the local model are
removed afterwards, so the index holds only the models in use. Prints questions only, never
document content.

Exit codes: 0 done, 1 nothing to measure, 2 invalid settings.
"""

import argparse
import asyncio
import dataclasses
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from app.agent.interface import (
    AgentConfigurationError,
    BedrockEmbedder,
    LocalEmbedder,
    ScriptedEmbedder,
    check_embedding_settings,
)
from app.benchmark.embeddings import BenchmarkEmbedder, ModelReport, load_questions, run
from app.core.db import Database, database_url
from app.core.settings import Settings, get_settings
from app.knowledge.interface import KnowledgeService

QUESTIONS: Final = Path(__file__).resolve().parents[3] / "data" / "benchmark" / "wissen.json"
MODEL_CACHE: Final = Path("/tmp/benchmark-models")  # noqa: S108 - throwaway container


def _embedder(name: str, settings: Settings) -> BenchmarkEmbedder:
    match name:
        case "scripted":
            return ScriptedEmbedder()
        case "bedrock":
            bedrock = settings.model_copy(update={"agent_model_mode": "bedrock"})
            check_embedding_settings(bedrock)
            return BedrockEmbedder(bedrock)
        case _:
            return LocalEmbedder(MODEL_CACHE)


def _print(report: ModelReport) -> None:
    n = report.questions
    sys.stdout.write(
        f"model: {report.model}\nquestions: {n}\n"
        f"indexed chunks: {report.indexed_chunks} in {report.index_seconds} s\n"
        f"hit@1 vector: {report.hit1_vector}/{n}\nhit@3 vector: {report.hit3_vector}/{n}\n"
        f"hit@3 hybrid: {report.hit3_hybrid}/{n}\n"
        f"query ms median: {report.query_ms_median}, p95: {report.query_ms_p95}\n"
        f"input tokens: {report.input_tokens}\ncost usd: {report.cost_usd}\n"
    )
    for miss in report.misses:
        sys.stdout.write(f"miss (hybrid): {miss}\n")
    summary = dataclasses.asdict(report) | {"cost_usd": str(report.cost_usd)}
    sys.stdout.write(f"json: {json.dumps(summary, ensure_ascii=False)}\n")


async def _run(name: str, questions_path: Path) -> int:
    settings = get_settings()
    try:
        embedder = _embedder(name, settings)
    except AgentConfigurationError as exc:
        sys.stderr.write(f"invalid settings: {exc}\n")
        return 2
    questions = load_questions(questions_path)
    db = Database(database_url(settings))
    try:
        if await KnowledgeService(db, settings, None).chunk_count() == 0:
            sys.stderr.write("nothing indexed: sync the knowledge base first\n")
            return 1
        report = await run(db, settings, embedder, questions)
        if name == "local":
            await KnowledgeService(db, settings, None).drop_embeddings(embedder.model)
    finally:
        await db.dispose()
    _print(report)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.benchmark.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    embeddings = commands.add_parser("embeddings", help="compare embedding models")
    embeddings.add_argument("--embedder", choices=["scripted", "bedrock", "local"], required=True)
    embeddings.add_argument("--questions", type=Path, default=QUESTIONS)
    args = parser.parse_args(argv)
    return asyncio.run(_run(args.embedder, args.questions))


if __name__ == "__main__":
    sys.exit(main())
