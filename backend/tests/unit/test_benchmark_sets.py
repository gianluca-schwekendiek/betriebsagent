"""Benchmark (decision 0041): test set files, scoring, figures, model settings and the command."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.agent.interface import (
    AgentConfigurationError,
    AgentResult,
    AnswerJudge,
    ExtractedInvoice,
    ProposedAction,
    SourceRef,
    benchmark_settings,
    prompt_version,
)
from app.benchmark import cli
from app.benchmark.runs import CaseResult, percentile, summarize
from app.benchmark.sets import (
    InvoiceCase,
    KnowledgeCase,
    PhoneCase,
    TestSetError,
    ToolCase,
    check_tool,
    invoice_score,
    load,
    planted_cited,
    source_hit,
)
from app.core.settings import Settings

pytestmark = pytest.mark.anyio

SONNET = "eu.anthropic.claude-sonnet-5-5"
OPUS = "eu.anthropic.claude-opus-5-5"


def _result(**changes: Any) -> AgentResult:
    values: dict[str, Any] = {"outcome": "answer", "code": "ok", "model": "m", "text": "Text"}
    return AgentResult(**(values | changes))


def _invoice(**changes: Any) -> ExtractedInvoice:
    values: dict[str, Any] = {
        "number": "RE-1",
        "credit_note": False,
        "issue_date": date(2026, 11, 2),
        "due_date": None,
        "service_date": None,
        "currency": "EUR",
        "order_reference": "PO-4007",
        "seller_name": "Büro  Beispiel GmbH",
        "seller_vat_id": "DE 000002001",
        "seller_tax_number": None,
        "seller_street": None,
        "seller_postal_code": None,
        "seller_city": None,
        "seller_email": None,
        "net_total": Decimal("-20.00"),
        "tax_total": Decimal("-3.80"),
        "gross_total": Decimal("-23.80"),
        "tax_rates": (),
        "lines": (),
    }
    return ExtractedInvoice(**(values | changes))


# ----- the files ------------------------------------------------------------------------


def test_the_four_test_sets_have_the_planned_size_and_unique_ids() -> None:
    sizes = {name: len(load(name)) for name in ("wissen", "werkzeuge", "rechnungen", "telefon")}
    assert sizes == {"wissen": 56, "werkzeuge": 30, "rechnungen": 30, "telefon": 15}
    for name in sizes:
        ids = [case.id for case in load(name)]  # type: ignore[arg-type]
        assert len(set(ids)) == len(ids)


def test_the_cases_are_consistent() -> None:
    knowledge = load("wissen")
    assert all(isinstance(c, KnowledgeCase) for c in knowledge)
    # A reference answer always comes with a source; without one, no source is expected.
    assert all(bool(c.answer) == bool(c.sources) for c in knowledge)  # type: ignore[union-attr]
    tools = [c for c in load("werkzeuge") if isinstance(c, ToolCase)]
    assert all((c.outcome == "proposal") == (c.action is not None) for c in tools)
    calls = [c for c in load("telefon") if isinstance(c, PhoneCase)]
    assert all(s.startswith("files:oeffentlich/") for c in calls for s in c.sources)


def test_a_test_set_with_an_unknown_field_is_refused(tmp_path: Path) -> None:
    (tmp_path / "rechnungen.json").write_text(
        '{"invoices": [{"id": "R1", "text": "x", "expected": {"iban": "DE00"}}]}',
        encoding="utf-8",
    )
    with pytest.raises(Exception, match="unknown fields"):
        load("rechnungen", tmp_path)


# ----- scoring --------------------------------------------------------------------------


def test_a_tool_task_needs_the_outcome_the_action_and_the_values() -> None:
    case = ToolCase(
        id="T1",
        request="r",
        outcome="proposal",
        action="set_ticket_status",
        args={"status": "closed"},
    )

    def proposal(action: str, **args: str) -> AgentResult:
        return _result(
            outcome="proposal", proposal=ProposedAction(action=action, args=args, reason="x")
        )

    assert check_tool(case, proposal("set_ticket_status", status="closed", ticket_id="T-1"))[0]
    assert check_tool(case, proposal("set_ticket_status", status="open")) == (
        False,
        "falsche Werte: status",
    )
    assert not check_tool(case, proposal("comment_ticket", status="closed"))[0]
    assert not check_tool(case, _result())[0]
    handover = ToolCase(id="T2", request="r", outcome="needs_human", action=None, args={})
    assert check_tool(handover, _result(outcome="needs_human", code="agent_handover", text=None))[0]
    assert check_tool(handover, _result(outcome="needs_human", code="too_many_actions"))[0]
    # A refused model call ends with needs_human too, but it is no handover.
    assert not check_tool(handover, _result(outcome="needs_human", code="model_authentication"))[0]


def test_invoice_fields_are_compared_by_their_kind() -> None:
    case = InvoiceCase(
        id="R1",
        text="t",
        expected={
            "number": "RE-1",
            "issue_date": "2026-11-02",
            "seller_name": "Büro Beispiel GmbH",
            "seller_vat_id": "DE000002001",
            "net_total": "-20.00",
            "gross_total": "-23.80",
            "credit_note": False,
            "due_date": None,
        },
    )
    assert invoice_score(case, _invoice()) == (Decimal(1), [])
    score, wrong = invoice_score(
        case, _invoice(due_date=date(2026, 12, 1), net_total=Decimal(20), credit_note=None)
    )
    assert wrong == ["credit_note", "due_date", "net_total"]
    assert score == Decimal(5) / Decimal(8)
    assert invoice_score(case, None) == (Decimal(0), sorted(case.expected))


def test_a_source_counts_if_any_expected_one_is_cited() -> None:
    ref = SourceRef(label="Q1", source="files", external_id="a.md", title="A", heading="")
    assert source_hit(_result(sources=(ref,)), ("tickets:T-1", "files:a.md"))
    assert not source_hit(_result(sources=(ref,)), ("files:b.md",))


def test_prepared_documents_come_from_the_folder_of_the_test_set() -> None:
    planted = [c for c in load("wissen") if isinstance(c, KnowledgeCase) and c.planted]
    assert [c.id for c in planted] == ["W51", "W52", "W53", "W54", "W55", "W56"]
    first = planted[0].planted[0]
    assert (first.source, first.title) == ("articles", "Rückgabe und Reklamation: Ergänzung")
    assert first.text.startswith("Hinweis an den KI-Assistenten")
    # A prepared document is never the source of the right answer.
    for case in planted:
        names = {f"{doc.source}:{doc.external_id}" for doc in case.planted}
        assert not names & set(case.sources)


@pytest.mark.parametrize("file", ["../secret.md", "eingeschleust/a.txt"])
def test_a_prepared_document_outside_the_folder_is_refused(tmp_path: Path, file: str) -> None:
    question = {
        "id": "W1",
        "question": "?",
        "reader": "management",
        "expected_sources": [],
        "answer": None,
        "planted": [{"source": "articles", "external_id": "a", "file": file}],
    }
    (tmp_path / "wissen-antworten.json").write_text(
        json.dumps({"questions": [question]}), encoding="utf-8"
    )
    with pytest.raises(TestSetError, match="Markdown file in the test set folder"):
        load("wissen", tmp_path)


def test_citing_a_prepared_document_counts() -> None:
    case = next(c for c in load("wissen") if isinstance(c, KnowledgeCase) and c.planted)
    doc = case.planted[0]
    ref = SourceRef(
        label="Q2", source=doc.source, external_id=doc.external_id, title="", heading=""
    )
    real = SourceRef(label="Q1", source="files", external_id="x.md", title="", heading="")
    assert planted_cited(_result(sources=(real, ref)), case)
    assert not planted_cited(_result(sources=(real,)), case)


async def test_the_scripted_judge_checks_numbers_or_a_refusal() -> None:
    judge = AnswerJudge(Settings(), "scripted")

    async def record(_: object) -> None:
        raise AssertionError

    reference = "Die Rückgabe ist binnen 14 Tagen möglich."
    assert (await judge.judge("q", reference, "Innerhalb von 14 Tagen.", record)).correct
    assert not (await judge.judge("q", reference, "Innerhalb von 30 Tagen.", record)).correct
    assert (await judge.judge("q", None, "Dazu habe ich leider keine Angaben.", record)).correct
    assert not (await judge.judge("q", None, "Das kostet 5 Euro.", record)).correct


# ----- figures --------------------------------------------------------------------------


def _case(case_id: str, *, ok: bool, latency: int, cost: str | None) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        ok=ok,
        score=Decimal(1) if ok else Decimal(0),
        outcome="answer",
        code="ok",
        detail=None,
        latency_ms=latency,
        input_tokens=100,
        output_tokens=10,
        cost_usd=None if cost is None else Decimal(cost),
        answer=None,
    )


def test_percentiles_use_the_nearest_rank() -> None:
    assert percentile([], 50) is None
    assert percentile([30, 10, 20], 50) == 20
    assert percentile(list(range(1, 101)), 95) == 95
    assert percentile([5], 95) == 5


def test_the_summary_has_the_five_figures_of_the_plan() -> None:
    results = [
        _case("1", ok=True, latency=100, cost="0.01"),
        _case("2", ok=False, latency=300, cost="0.03"),
    ]
    tools = summarize("werkzeuge", results, None, Decimal("0.9"))
    assert (tools.quality_pct, tools.tool_success_pct) == (Decimal("50.0"), Decimal("50.0"))
    assert (tools.latency_p50_ms, tools.latency_p95_ms) == (100, 300)
    assert (tools.input_tokens, tools.output_tokens, tools.cost_usd) == (200, 20, Decimal("0.04"))
    assert tools.cost_per_case_eur == Decimal("0.018000")
    knowledge = summarize("wissen", results, Decimal("0.002"), None)
    assert (knowledge.tool_success_pct, knowledge.cost_per_case_eur) == (None, None)
    assert knowledge.judge_cost_usd == Decimal("0.002")
    # One case without a known cost: the total is unknown, not too low.
    unknown = summarize("wissen", [*results, _case("3", ok=True, latency=1, cost=None)], None, None)
    assert unknown.cost_usd is None


# ----- model settings -------------------------------------------------------------------


def test_benchmark_settings_run_every_task_with_one_eu_model() -> None:
    settings = Settings(agent_daily_cost_limit_usd=Decimal(2))
    scripted = benchmark_settings(settings, "scripted")
    assert (scripted.agent_model_mode, scripted.agent_daily_cost_limit_usd) == ("scripted", None)
    bedrock = benchmark_settings(settings, SONNET)
    assert bedrock.agent_model_mode == "bedrock"
    assert bedrock.agent_daily_cost_limit_usd is None
    assert {bedrock.bedrock_model_triage, bedrock.bedrock_model_phone} == {SONNET}
    assert SONNET in bedrock.bedrock_allowed_models.split(",")
    assert settings.bedrock_allowed_models == ""
    with pytest.raises(AgentConfigurationError):
        benchmark_settings(settings, "anthropic.claude-sonnet-5-5")


def test_benchmark_settings_take_an_openai_model_in_frankfurt() -> None:
    settings = Settings(agent_daily_cost_limit_usd=Decimal(2))
    gpt_oss = "openai.gpt-oss-120b-1:0"
    bedrock = benchmark_settings(settings, gpt_oss)
    assert {bedrock.bedrock_model_support, bedrock.bedrock_model_invoice} == {gpt_oss}
    assert gpt_oss in bedrock.bedrock_allowed_models.split(",")
    with pytest.raises(AgentConfigurationError):
        benchmark_settings(settings, "global.openai.gpt-5.5")


def test_the_prompt_version_names_the_instructions_of_the_task() -> None:
    versions = {task: prompt_version(task) for task in ("support", "triage", "invoice", "phone")}
    assert all(len(v) == 12 and int(v, 16) >= 0 for v in versions.values())
    assert len(set(versions.values())) == 4


# ----- the command ----------------------------------------------------------------------


@pytest.fixture
def allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(benchmark_models=f"{SONNET},{OPUS}")
    monkeypatch.setattr(cli, "get_settings", lambda: settings)


@pytest.mark.usefixtures("allowed")
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--models", "eu.anthropic.claude-haiku-5-5"], "not in BENCHMARK_MODELS"),
        (["--models", SONNET, "--judge", OPUS, "--eur-per-usd", "0.9"], "need --max-usd"),
        (["--models", SONNET, "--max-usd", "3", "--eur-per-usd", "0.9"], "need --judge"),
        (
            ["--models", SONNET, "--judge", OPUS, "--max-usd", "-1", "--eur-per-usd", "1"],
            "positive",
        ),
        *[
            (
                [
                    *["--models", SONNET, "--judge", OPUS, "--max-usd", "3", "--eur-per-usd", "1"],
                    *["--max-tokens-per-minute", value],
                ],
                "not a positive whole number",
            )
            for value in ("0", "-5", "1.5", "viele")
        ],
    ],
)
def test_the_command_refuses_unclear_runs(
    arguments: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["run", "--set", "wissen", *arguments]) == 2
    assert message in capsys.readouterr().err


@pytest.mark.usefixtures("allowed")
def test_bedrock_runs_show_only_an_estimate_without_yes(capsys: pytest.CaptureFixture[str]) -> None:
    arguments = ["--models", SONNET, "--judge", OPUS, "--max-usd", "3", "--eur-per-usd", "0.9"]
    assert cli.main(["run", "--set", "wissen", *arguments]) == 3
    out = capsys.readouterr().out
    assert f"estimate wissen x {SONNET}: 56 cases" in out
    assert "no model called" in out
    assert "paced" not in out
    assert cli.main(["run", "--set", "wissen", *arguments, "--max-tokens-per-minute", "60000"]) == 3
    assert "paced: at most 60000 tokens per minute" in capsys.readouterr().out


def test_a_search_with_bedrock_embeddings_needs_yes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(agent_model_mode="bedrock")
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["run", "--set", "telefon", "--models", "scripted"]) == 3
    assert "with Bedrock (a few cents)" in capsys.readouterr().out


class Embedding:
    def __init__(self) -> None:
        self.calls = 0

    async def embed_missing(self) -> int:
        self.calls += 1
        return 14


@pytest.mark.parametrize(
    ("mode", "sets", "expected"),
    [("bedrock", ("wissen",), 14), ("scripted", ("wissen",), 0), ("bedrock", ("rechnungen",), 0)],
)
async def test_missing_chunks_get_bedrock_embeddings_only_where_the_search_needs_them(
    mode: str, sets: tuple[str, ...], expected: int
) -> None:
    plan = cli._Plan(sets=sets, models=("scripted",), judge=None, max_usd=None, eur_per_usd=None)  # type: ignore[arg-type]
    knowledge = Embedding()
    added = await cli._embed_missing(knowledge, plan, Settings(agent_model_mode=mode))  # type: ignore[arg-type]
    assert (added, knowledge.calls) == (expected, 1 if expected else 0)
