"""Embedding benchmark: `python -m app.benchmark.cli embeddings --embedder scripted|bedrock|local`.

- scripted: fixed test vectors, no model (for checks).
- bedrock: the configured Bedrock model. Calls the model and costs money; run it only after
  approval, inside the api container (the only one with the key).
- local: the local model in the benchmark container; downloads it once.

The knowledge base must be synced before (the API does it). Embeddings of the local model are
removed afterwards, so the index holds only the models in use. Prints questions only, never
document content.

Exit codes: 0 done, 1 nothing to measure, 2 invalid settings.

Test sets (decision 0041): `python -m app.benchmark.cli run --set wissen --models scripted`.
Models other than "scripted" must be listed in BENCHMARK_MODELS, call Bedrock and cost money:
without --yes the command only prints an estimate and calls no model. They need --max-usd (limit
of the run), --eur-per-usd (rate stored with the run) and, for wissen and telefon, --judge.
--max-tokens-per-minute keeps each tested model below its token quota per minute on Bedrock.

Exit codes of run: 0 all runs completed, 1 a run stopped at its limit or failed, 2 invalid
arguments or settings, 3 only the estimate was printed.
"""

import argparse
import asyncio
import dataclasses
import json
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from app.agent.interface import (
    AgentConfigurationError,
    BedrockEmbedder,
    LocalEmbedder,
    ScriptedEmbedder,
    benchmark_settings,
    check_embedding_settings,
    create_embedder,
    estimate_usd,
)
from app.approvals.interface import ApprovalService
from app.benchmark.embeddings import BenchmarkEmbedder, ModelReport, load_questions, run
from app.benchmark.runs import SCRIPTED, BenchmarkRunner, BenchmarkStore, Pace, RunInfo
from app.benchmark.sets import TEST_SETS, TestSet, load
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


# Annahme for the estimate: tokens of one case (input, output), and of one judgement.
_CASE_TOKENS: Final[dict[TestSet, tuple[int, int]]] = {
    "wissen": (6000, 400),
    "werkzeuge": (8000, 400),
    "rechnungen": (2500, 700),
    "telefon": (5000, 200),
}
_JUDGE_TOKENS: Final = (800, 60)
_JUDGED: Final = frozenset({"wissen", "telefon"})


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class _Plan:
    sets: tuple[TestSet, ...]
    models: tuple[str, ...]
    judge: str | None
    max_usd: Decimal | None
    eur_per_usd: Decimal | None
    max_tokens_per_minute: int | None = None


def _whole_number(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number <= 0:
        msg = f"not a positive whole number: {value}"
        raise ValueError(msg)
    return number


def _decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        msg = f"not a number: {value}"
        raise ValueError(msg) from None
    if not number.is_finite() or number <= 0:
        msg = f"not a positive number: {value}"
        raise ValueError(msg)
    return number


def _plan(args: argparse.Namespace, settings: Settings) -> _Plan:
    """Checks the arguments; raises ValueError with a message for the user."""
    allowed = {entry.strip() for entry in settings.benchmark_models.split(",")} - {""}
    models = tuple(dict.fromkeys(m.strip() for m in args.models.split(",") if m.strip()))
    judge = args.judge
    for model in (*models, *([judge] if judge else [])):
        if model != SCRIPTED and model not in allowed:
            msg = f"model {model} is not in BENCHMARK_MODELS"
            raise ValueError(msg)
        benchmark_settings(settings, model)
    sets = TEST_SETS if args.set == "all" else (args.set,)
    plan = _Plan(
        sets=sets,
        models=models,
        judge=judge,
        max_usd=_decimal(args.max_usd),
        eur_per_usd=_decimal(args.eur_per_usd),
        max_tokens_per_minute=_whole_number(args.max_tokens_per_minute),
    )
    if not models:
        msg = "no model given"
        raise ValueError(msg)
    if any(m != SCRIPTED for m in (*models, *([judge] if judge else []))):
        if plan.max_usd is None or plan.eur_per_usd is None:
            msg = "Bedrock models need --max-usd and --eur-per-usd"
            raise ValueError(msg)
        if any(s in _JUDGED for s in sets) and judge is None:
            msg = "wissen and telefon with Bedrock models need --judge"
            raise ValueError(msg)
    return plan


def _estimate(plan: _Plan, settings: Settings) -> tuple[list[str], bool]:
    """Lines of the estimate and whether anything costs money."""
    lines, paid = [], False
    searches = any(test_set != "rechnungen" for test_set in plan.sets)
    if searches and settings.agent_model_mode == "bedrock":
        # The knowledge search embeds every query with the embedding model of the app.
        paid = True
        lines.append(
            "knowledge search embeds missing chunks and queries with Bedrock (a few cents)"
        )
    for test_set in plan.sets:
        cases = len(load(test_set))
        tokens_in, tokens_out = _CASE_TOKENS[test_set]
        for model in plan.models:
            cost = estimate_usd(model, cases * tokens_in, cases * tokens_out)
            judge_cost = None
            if test_set in _JUDGED and plan.judge:
                judge_cost = estimate_usd(
                    plan.judge, cases * _JUDGE_TOKENS[0], cases * _JUDGE_TOKENS[1]
                )
            paid = paid or model != SCRIPTED or (plan.judge not in {None, SCRIPTED})
            lines.append(
                f"estimate {test_set} x {model}: {cases} cases, about {cost} USD"
                + (f" + judge {judge_cost} USD" if judge_cost is not None else "")
            )
    if plan.max_tokens_per_minute is not None:
        lines.append(
            f"paced: at most {plan.max_tokens_per_minute} tokens per minute of each tested model"
        )
    return lines, paid


def _print_run(info: RunInfo) -> None:
    figures = {
        "set": info.test_set,
        "model": info.model,
        "status": info.status,
        "cases": f"{info.cases_done}/{info.cases_total}",
        "quality_pct": info.quality_pct,
        "tool_success_pct": info.tool_success_pct,
        "latency_p50_ms": info.latency_p50_ms,
        "latency_p95_ms": info.latency_p95_ms,
        "cost_per_case_eur": info.cost_per_case_eur,
        "input_tokens": info.input_tokens,
        "output_tokens": info.output_tokens,
        "cost_usd": info.cost_usd,
        "judge_cost_usd": info.judge_cost_usd,
        "prompt_version": info.prompt_version,
        "run": info.id,
    }
    sys.stdout.write("json: " + json.dumps(figures, default=str, ensure_ascii=False) + "\n")


async def _embed_missing(knowledge: KnowledgeService, plan: _Plan, settings: Settings) -> int:
    """With Bedrock embeddings, the search needs a vector for every chunk, as in operation.

    The sync on the command line makes none; the API makes them only in bedrock mode.
    """
    searches = any(test_set != "rechnungen" for test_set in plan.sets)
    if not searches or settings.agent_model_mode != "bedrock":
        return 0
    return await knowledge.embed_missing()


async def _run_sets(plan: _Plan, settings: Settings) -> int:
    db = Database(database_url(settings))
    try:
        knowledge = KnowledgeService(db, settings, None)
        if await knowledge.chunk_count() == 0:
            sys.stderr.write("nothing indexed: sync the knowledge base first\n")
            return 1
        embedder = create_embedder(settings)
        searching = KnowledgeService(db, settings, embedder)
        added = await _embed_missing(searching, plan, settings)
        if added:
            sys.stdout.write(f"embedded {added} chunks for the knowledge search\n")
        runner = BenchmarkRunner(
            BenchmarkStore(db),
            settings,
            knowledge=searching,
            embedder=embedder,
            assignees=list((await ApprovalService(db, settings).current_policy()).assignees),
        )
        # One pace per model: its quota counts over all test sets of this command.
        limit = plan.max_tokens_per_minute
        first_case = sum(_CASE_TOKENS[plan.sets[0]])
        paces = {m: Pace(limit, first_case) for m in plan.models} if limit is not None else {}
        complete = True
        for test_set in plan.sets:
            for model in plan.models:
                info = await runner.run(
                    test_set,
                    model,
                    judge_model=plan.judge,
                    max_usd=plan.max_usd,
                    eur_per_usd=plan.eur_per_usd,
                    pace=paces.get(model),
                )
                _print_run(info)
                complete = complete and info.status == "completed"
    finally:
        await db.dispose()
    return 0 if complete else 1


def _test_sets(args: argparse.Namespace) -> int:
    settings = get_settings()
    try:
        plan = _plan(args, settings)
    except (ValueError, AgentConfigurationError) as exc:
        sys.stderr.write(f"invalid arguments: {exc}\n")
        return 2
    lines, paid = _estimate(plan, settings)
    for line in lines:
        sys.stdout.write(line + "\n")
    if paid and not args.yes:
        sys.stdout.write("no model called: add --yes to run (costs money)\n")
        return 3
    return asyncio.run(_run_sets(plan, settings))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.benchmark.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    embeddings = commands.add_parser("embeddings", help="compare embedding models")
    embeddings.add_argument("--embedder", choices=["scripted", "bedrock", "local"], required=True)
    embeddings.add_argument("--questions", type=Path, default=QUESTIONS)
    runs = commands.add_parser("run", help="run test sets against models and store the runs")
    runs.add_argument("--set", choices=[*TEST_SETS, "all"], required=True)
    runs.add_argument(
        "--models", required=True, help="comma-separated; scripted or BENCHMARK_MODELS"
    )
    runs.add_argument("--judge", help="model that compares answers in words with the reference")
    runs.add_argument("--max-usd", help="cost limit of each run in USD")
    runs.add_argument("--eur-per-usd", help="exchange rate stored with the run")
    runs.add_argument(
        "--max-tokens-per-minute",
        help="token quota per minute of a tested model on Bedrock; the run waits between cases",
    )
    runs.add_argument("--yes", action="store_true", help="call the models (costs money)")
    args = parser.parse_args(argv)
    if args.command == "run":
        return _test_sets(args)
    return asyncio.run(_run(args.embedder, args.questions))


if __name__ == "__main__":
    sys.exit(main())
