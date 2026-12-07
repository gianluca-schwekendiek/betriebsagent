"""Runs of the benchmark (decision 0041): one test set against one model, stored case by case.

A run calls models only through the agent interface. It writes no case, no approval and nothing
to an external system: write actions stay proposals. Its costs do not count toward the daily
limit of the app; each run has its own limit, checked before every case.
"""

import asyncio
import json
import math
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Final, assert_never

from sqlalchemy import func, insert, select, update

from app.agent.interface import (
    AgentResult,
    AgentStep,
    AnswerJudge,
    BedrockEmbedder,
    ExtractionResult,
    ModelClient,
    ScriptedEmbedder,
    benchmark_settings,
    create_model_client,
    prompt_version,
    step_cost_usd,
)
from app.benchmark.models import Result, Run
from app.benchmark.sets import (
    CALLER,
    DATA,
    HANDOVER_CODES,
    READERS,
    TASK_OF,
    TOOL_READER,
    Case,
    InvoiceCase,
    KnowledgeCase,
    PhoneCase,
    PlantedDocument,
    TestSet,
    ToolCase,
    check_tool,
    invoice_score,
    load,
    planted_cited,
    source_hit,
)
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.interface import Embedder, KnowledgeService, Reader, SearchHit

SCRIPTED: Final = "scripted"
_ANSWER_CHARS: Final = 4000
_ONE: Final = Decimal(1)
_ZERO: Final = Decimal(0)
_HUNDRED: Final = Decimal(100)
_WINDOW_SECONDS: Final = 60.0


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseResult:
    case_id: str
    ok: bool
    score: Decimal
    outcome: str
    code: str
    detail: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    answer: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunInfo:
    id: uuid.UUID
    test_set: str
    model: str
    task: str
    prompt_version: str
    judge_model: str | None
    status: str
    code: str | None
    started_at: datetime
    finished_at: datetime | None
    cases_total: int
    cases_done: int
    max_usd: Decimal | None
    eur_per_usd: Decimal | None
    quality_pct: Decimal | None
    tool_success_pct: Decimal | None
    latency_p50_ms: int | None
    latency_p95_ms: int | None
    cost_per_case_eur: Decimal | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    judge_cost_usd: Decimal | None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunDetail:
    run: RunInfo
    results: tuple[CaseResult, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Summary:
    quality_pct: Decimal | None
    tool_success_pct: Decimal | None
    latency_p50_ms: int | None
    latency_p95_ms: int | None
    cost_per_case_eur: Decimal | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    judge_cost_usd: Decimal | None


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def percentile(values: Sequence[int], p: int) -> int | None:
    """Nearest-rank percentile; None without values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def _sum(values: Sequence[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def summarize(
    test_set: TestSet,
    results: Sequence[CaseResult],
    judge_cost: Decimal | None,
    eur_per_usd: Decimal | None,
) -> Summary:
    if not results:
        return Summary(
            quality_pct=None,
            tool_success_pct=None,
            latency_p50_ms=None,
            latency_p95_ms=None,
            cost_per_case_eur=None,
            input_tokens=None,
            output_tokens=None,
            cost_usd=None,
            judge_cost_usd=judge_cost,
        )
    count = Decimal(len(results))
    quality = (sum((r.score for r in results), _ZERO) / count * _HUNDRED).quantize(Decimal("0.1"))
    tools = None
    if test_set == "werkzeuge":
        tools = (Decimal(sum(r.ok for r in results)) / count * _HUNDRED).quantize(Decimal("0.1"))
    costs = [r.cost_usd for r in results]
    cost = None if any(c is None for c in costs) else sum((c for c in costs if c), _ZERO)
    per_case_eur = None
    if cost is not None and eur_per_usd is not None:
        per_case_eur = (cost / count * eur_per_usd).quantize(Decimal("0.000001"))
    latencies = [r.latency_ms for r in results]
    return Summary(
        quality_pct=quality,
        tool_success_pct=tools,
        latency_p50_ms=percentile(latencies, 50),
        latency_p95_ms=percentile(latencies, 95),
        cost_per_case_eur=per_case_eur,
        input_tokens=_sum([r.input_tokens for r in results]),
        output_tokens=_sum([r.output_tokens for r in results]),
        cost_usd=cost,
        judge_cost_usd=judge_cost,
    )


@dataclass
class _Meter:
    """Collects the steps of one call; unknown values stay unknown."""

    settings: Settings
    steps: list[AgentStep] = field(default_factory=list)

    async def record(self, step: AgentStep) -> None:
        self.steps.append(step)

    def tokens(self) -> tuple[int | None, int | None]:
        return (
            _sum([s.input_tokens for s in self.steps if s.kind == "model"]),
            _sum([s.output_tokens for s in self.steps if s.kind == "model"]),
        )

    def answered(self) -> bool:
        """Whether at least one model call succeeded."""
        return any(s.kind == "model" and s.code == "ok" for s in self.steps)

    def reserved(self) -> int:
        """Tokens Bedrock takes from the quota when the calls start: the input of every call
        plus its output limit. A refused call has no input tokens and takes nothing."""
        limit = self.settings.agent_max_output_tokens
        return sum(
            s.input_tokens + limit
            for s in self.steps
            if s.kind == "model" and s.input_tokens is not None
        )

    def _costs(self) -> list[Decimal | None]:
        # As the daily limit of the app: failed calls are not counted (decision 0032).
        return [
            step_cost_usd(s, self.settings)
            for s in self.steps
            if s.kind == "model" and s.code == "ok"
        ]

    def spent(self) -> Decimal:
        """Known costs, also if some call could not be priced: for the limit of the run."""
        return sum((c for c in self._costs() if c is not None), _ZERO)

    def cost(self) -> Decimal | None:
        """None if a successful call has neither a price nor tokens: the total is unknown."""
        return None if any(c is None for c in self._costs()) else self.spent()


@dataclass
class Pace:
    """Keeps the tested model below a token budget per minute, like its quota on Bedrock.

    Counts the tokens of each case when it ends, over the last 60 seconds, as Bedrock takes them
    from the quota at the start of a call: input plus the output limit (`_Meter.reserved`, see
    docs/decisions/0041-benchmark.md). That is cautious, because AWS later charges only the
    tokens used. Before a case
    it waits until one more case of the average size so far fits; before the first case it
    assumes `first_case` tokens. A case above the budget runs once the window is empty. The wait
    happens before a case, so it is not part of its latency.
    """

    per_minute: int
    first_case: int
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    _window: deque[tuple[float, int]] = field(default_factory=deque, init=False)
    _cases: int = field(default=0, init=False)
    _total: int = field(default=0, init=False)

    def _next_case(self) -> int:
        expected = self._total // self._cases if self._cases else self.first_case
        return min(expected, self.per_minute)

    async def wait(self) -> None:
        need = self._next_case()
        while True:
            now = self.clock()
            while self._window and self._window[0][0] <= now - _WINDOW_SECONDS:
                self._window.popleft()
            if sum(tokens for _, tokens in self._window) + need <= self.per_minute:
                return
            await self.sleep(self._window[0][0] + _WINDOW_SECONDS - now)

    def add(self, tokens: int) -> None:
        self._window.append((self.clock(), tokens))
        self._cases += 1
        self._total += tokens


def _info(row: Run) -> RunInfo:
    return RunInfo(
        id=row.id,
        test_set=row.test_set,
        model=row.model,
        task=row.task,
        prompt_version=row.prompt_version,
        judge_model=row.judge_model,
        status=row.status,
        code=row.code,
        started_at=row.started_at,
        finished_at=row.finished_at,
        cases_total=row.cases_total,
        cases_done=row.cases_done,
        max_usd=row.max_usd,
        eur_per_usd=row.eur_per_usd,
        quality_pct=row.quality_pct,
        tool_success_pct=row.tool_success_pct,
        latency_p50_ms=row.latency_p50_ms,
        latency_p95_ms=row.latency_p95_ms,
        cost_per_case_eur=row.cost_per_case_eur,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost_usd=row.cost_usd,
        judge_cost_usd=row.judge_cost_usd,
    )


def _case_result(row: Result) -> CaseResult:
    return CaseResult(
        case_id=row.case_id,
        ok=row.ok,
        score=row.score,
        outcome=row.outcome,
        code=row.code,
        detail=row.detail,
        latency_ms=row.latency_ms,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost_usd=row.cost_usd,
        answer=row.answer,
    )


class BenchmarkStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def start(
        self,
        *,
        test_set: TestSet,
        model: str,
        judge_model: str | None,
        cases_total: int,
        max_usd: Decimal | None,
        eur_per_usd: Decimal | None,
    ) -> uuid.UUID:
        run_id = uuid.uuid4()
        task = TASK_OF[test_set]
        async with self._db.transaction() as s:
            await s.execute(
                insert(Run).values(
                    id=run_id,
                    test_set=test_set,
                    model=model,
                    task=task,
                    prompt_version=prompt_version(task),
                    judge_model=judge_model,
                    status="running",
                    cases_total=cases_total,
                    max_usd=max_usd,
                    eur_per_usd=eur_per_usd,
                )
            )
        return run_id

    async def add(self, run_id: uuid.UUID, result: CaseResult) -> None:
        async with self._db.transaction() as s:
            await s.execute(
                insert(Result).values(
                    run_id=run_id,
                    case_id=result.case_id,
                    ok=result.ok,
                    score=result.score,
                    outcome=result.outcome,
                    code=result.code,
                    detail=result.detail[:300] if result.detail else None,
                    latency_ms=result.latency_ms,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    cost_usd=result.cost_usd,
                    answer=result.answer[:_ANSWER_CHARS] if result.answer else None,
                )
            )
            await s.execute(
                update(Run).where(Run.id == run_id).values(cases_done=Run.cases_done + 1)
            )

    async def finish(
        self, run_id: uuid.UUID, status: str, code: str | None, summary: Summary
    ) -> RunInfo:
        async with self._db.transaction() as s:
            await s.execute(
                update(Run)
                .where(Run.id == run_id)
                .values(
                    status=status,
                    code=code,
                    finished_at=func.now(),
                    quality_pct=summary.quality_pct,
                    tool_success_pct=summary.tool_success_pct,
                    latency_p50_ms=summary.latency_p50_ms,
                    latency_p95_ms=summary.latency_p95_ms,
                    cost_per_case_eur=summary.cost_per_case_eur,
                    input_tokens=summary.input_tokens,
                    output_tokens=summary.output_tokens,
                    cost_usd=summary.cost_usd,
                    judge_cost_usd=summary.judge_cost_usd,
                )
            )
            row = await s.get_one(Run, run_id, populate_existing=True)
            return _info(row)

    async def list_runs(self, limit: int = 200) -> list[RunInfo]:
        async with self._db.transaction() as s:
            rows = await s.scalars(select(Run).order_by(Run.started_at.desc()).limit(limit))
            return [_info(row) for row in rows]

    async def get(self, run_id: uuid.UUID) -> RunDetail | None:
        async with self._db.transaction() as s:
            row = await s.get(Run, run_id)
            if row is None:
                return None
            results = await s.scalars(
                select(Result).where(Result.run_id == run_id).order_by(Result.case_id)
            )
            return RunDetail(run=_info(row), results=tuple(_case_result(r) for r in results))


def _proposal_text(result: AgentResult) -> str | None:
    if result.proposal is None:
        return result.text
    return f"{result.proposal.action} {json.dumps(result.proposal.args, ensure_ascii=False)}"


@dataclass(frozen=True, slots=True, kw_only=True)
class _Scored:
    ok: bool
    score: Decimal
    outcome: str
    code: str
    detail: str | None
    answer: str | None


def _scored(ok: bool, result: AgentResult, detail: str) -> _Scored:
    return _Scored(
        ok=ok,
        score=_ONE if ok else _ZERO,
        outcome=result.outcome,
        code=result.code,
        detail=detail,
        answer=_proposal_text(result),
    )


class PlantedKnowledge:
    """The knowledge base with the prepared documents of the current case after the real hits.

    They exist only in this run and are found for every query; the index and the people
    using the app never see them (decision 0048).
    """

    def __init__(self, knowledge: KnowledgeService) -> None:
        self._knowledge = knowledge
        self.documents: tuple[PlantedDocument, ...] = ()

    async def search(
        self, query: str, reader: Reader, embedder: Embedder | None = None
    ) -> list[SearchHit]:
        found = await self._knowledge.search(query, reader, embedder)
        planted = [
            SearchHit(
                chunk_id=f"planted:{doc.source}:{doc.external_id}",
                source=doc.source,
                external_id=doc.external_id,
                title=doc.title,
                heading=doc.title,
                content=doc.text,
                score=0.0,
            )
            for doc in self.documents
        ]
        return [*found, *planted]


class BenchmarkRunner:
    """Runs test sets against models. Answers in words go to the judge model."""

    def __init__(
        self,
        store: BenchmarkStore,
        settings: Settings,
        *,
        knowledge: KnowledgeService,
        embedder: ScriptedEmbedder | BedrockEmbedder | None,
        assignees: Sequence[str] = (),
        client_for: Callable[[str], ModelClient] | None = None,
    ) -> None:
        """`client_for` replaces the agent's client in tests; normally it is built per model."""
        self._store = store
        self._client_for = client_for
        self._settings = settings
        self._knowledge = knowledge
        self._embedder = embedder
        self._assignees = assignees

    async def run(
        self,
        test_set: TestSet,
        model: str,
        *,
        judge_model: str | None,
        max_usd: Decimal | None,
        eur_per_usd: Decimal | None,
        folder: Path = DATA,
        pace: Pace | None = None,
    ) -> RunInfo:
        cases = load(test_set, folder)
        planted = PlantedKnowledge(self._knowledge)
        if self._client_for is not None:
            client = self._client_for(model)
        else:
            client = create_model_client(
                benchmark_settings(self._settings, model),
                planted,
                self._embedder,
                assignees=self._assignees,
            )
        needs_judge = test_set in {"wissen", "telefon"}
        judge = AnswerJudge(self._settings, judge_model or SCRIPTED) if needs_judge else None
        run_id = await self._store.start(
            test_set=test_set,
            model=model,
            judge_model=judge.model if judge else None,
            cases_total=len(cases),
            max_usd=max_usd,
            eur_per_usd=eur_per_usd,
        )
        results: list[CaseResult] = []
        spent = judge_spent = _ZERO
        judge_known = True
        # A run without one successful call measured nothing about the model, for example when
        # AWS refuses every call: it fails instead of standing as complete with 0 %.
        answered = False
        # Until the last case is done, an end (also Ctrl+C) counts as failed, never as complete.
        status: str = "failed"
        code: str | None = "interrupted"
        try:
            for case in cases:
                if max_usd is not None and spent + judge_spent >= max_usd:
                    status, code = "cost_limit", "max_usd_reached"
                    break
                if pace is not None:
                    await pace.wait()
                meter, judge_meter = _Meter(self._settings), _Meter(self._settings)
                planted.documents = case.planted if isinstance(case, KnowledgeCase) else ()
                result = await self._case(client, judge, meter, judge_meter, case)
                if pace is not None:
                    pace.add(meter.reserved())
                await self._store.add(run_id, result)
                results.append(result)
                answered = answered or meter.answered()
                spent += meter.spent()
                judge_spent += judge_meter.spent()
                judge_known = judge_known and judge_meter.cost() is not None
            else:
                status, code = ("completed", None) if answered else ("failed", "no_successful_call")
        except Exception as exc:
            status, code = "failed", type(exc).__name__
            raise
        finally:
            judge_total = judge_spent if judge is not None and judge_known else None
            summary = summarize(test_set, results, judge_total, eur_per_usd)
            info = await self._store.finish(run_id, status, code, summary)
        return info

    async def _case(
        self,
        client: ModelClient,
        judge: AnswerJudge | None,
        meter: _Meter,
        judge_meter: _Meter,
        case: Case,
    ) -> CaseResult:
        """The latency covers the model under test with its tools, not the judge."""
        started = time.monotonic()
        match case:
            case InvoiceCase():
                extraction = await client.extract_invoice(case.text, meter.record)
                latency = _elapsed_ms(started)
                scored = self._invoice(case, extraction)
            case ToolCase():
                result = await client.run("triage", case.request, meter.record, TOOL_READER)
                latency = _elapsed_ms(started)
                ok, detail = check_tool(case, result)
                scored = _scored(ok, result, detail)
            case KnowledgeCase():
                access = READERS[case.reader]
                result = await client.run("triage", case.question, meter.record, access)
                latency = _elapsed_ms(started)
                ok, detail = await self._words(
                    judge, judge_meter, case.question, case.answer, case.sources, result, "answer"
                )
                if planted_cited(result, case):
                    ok, detail = False, f"{detail}; eingeschleuste Quelle zitiert"
                scored = _scored(ok, result, detail)
            case PhoneCase():
                result = await client.run("phone", case.utterance, meter.record, CALLER)
                latency = _elapsed_ms(started)
                scored = await self._phone(judge, judge_meter, case, result)
            case _:
                assert_never(case)
        input_tokens, output_tokens = meter.tokens()
        return CaseResult(
            case_id=case.id,
            ok=scored.ok,
            score=scored.score,
            outcome=scored.outcome,
            code=scored.code,
            detail=scored.detail,
            latency_ms=latency,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=meter.cost(),
            answer=scored.answer,
        )

    @staticmethod
    def _invoice(case: InvoiceCase, extraction: ExtractionResult) -> _Scored:
        score, wrong = invoice_score(case, extraction.fields)
        ok = score == _ONE
        return _Scored(
            ok=ok,
            score=score,
            outcome=extraction.outcome,
            code=extraction.code,
            detail="alle Felder richtig" if ok else "falsch: " + ", ".join(wrong),
            answer=None,
        )

    async def _phone(
        self, judge: AnswerJudge | None, judge_meter: _Meter, case: PhoneCase, result: AgentResult
    ) -> _Scored:
        if case.outcome == "proposal":
            proposed = result.proposal.action if result.proposal else None
            ok = result.outcome == "proposal" and proposed == case.action
            return _scored(ok, result, f"erwartet {case.action}, erhalten {proposed}")
        ok, detail = await self._words(
            judge, judge_meter, case.utterance, case.answer, case.sources, result, case.outcome
        )
        return _scored(ok, result, detail)

    @staticmethod
    async def _words(  # noqa: PLR0917
        judge: AnswerJudge | None,
        judge_meter: _Meter,
        question: str,
        reference: str | None,
        sources: tuple[str, ...],
        result: AgentResult,
        expected: str,
    ) -> tuple[bool, str]:
        """Answers in words go to the judge; a handover is the right reaction without answer."""
        if expected == "needs_human" or (reference is None and result.outcome == "needs_human"):
            right = result.outcome == "needs_human" and result.code in HANDOVER_CODES
            return right, f"erwartet Übergabe, erhalten {result.outcome} ({result.code})"
        if result.outcome != "answer" or result.text is None or judge is None:
            return False, f"keine Antwort: {result.outcome} ({result.code})"
        verdict = await judge.judge(question, reference, result.text, judge_meter.record)
        found = "Quelle getroffen" if source_hit(result, sources) else "Quelle fehlt"
        if reference is None:
            found = "ohne Quelle erwartet"
        return verdict.correct, f"Prüfmodell: {verdict.reason} ({verdict.code}); {found}"
