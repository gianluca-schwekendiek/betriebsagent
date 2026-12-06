"""Ticket triage: tools, conversation history, hand-over and the daily cost limit."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any, ClassVar

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agent.client import PydanticModelClient, message_history
from app.agent.interface import (
    AgentAccess,
    AgentConfigurationError,
    AgentResult,
    AgentStep,
    ChatTurn,
    DayCosts,
    check_cost_limit,
    day_estimate,
)
from app.agent.providers import model_id_for, scripted_model
from app.core.settings import Settings
from tests.unit.test_agent import FakeReader

pytestmark = pytest.mark.anyio

NO_COSTS = DayCosts(
    priced_usd=Decimal(0), unpriced_input_tokens=0, unpriced_output_tokens=0, unmeasured_calls=0
)


class Triage:
    """Runs the triage agent with a given model and records steps and reads."""

    def __init__(self, model: Model | None = None, **settings: Any) -> None:
        self.reader = FakeReader()
        values: dict[str, Any] = {"app_env": "test", "agent_model_mode": "scripted"} | settings
        self.settings = Settings(**values)
        self.model = model or scripted_model("triage")
        self.steps: list[AgentStep] = []
        self.costs = NO_COSTS

    async def _record(self, step: AgentStep) -> None:
        self.steps.append(step)

    @asynccontextmanager
    async def _open(self, _settings: Settings) -> AsyncIterator[Any]:
        yield self.reader

    async def _spent(self) -> DayCosts:
        return self.costs

    async def run(self, request: str, history: Sequence[ChatTurn] = ()) -> AgentResult:
        client = PydanticModelClient(
            self.settings,
            lambda _settings, _task: self.model,
            self._open,
            spent_today=self._spent,
            assignees=("support-1", "support-2"),
        )
        return await client.run("triage", request, self._record, AgentAccess(), history)


def _user(text: str) -> ChatTurn:
    return ChatTurn(role="user", text=text)


def _agent(text: str) -> ChatTurn:
    return ChatTurn(role="agent", text=text)


# ----- history ------------------------------------------------------------------------


def test_history_alternates_and_starts_with_the_user() -> None:
    history = [
        _agent("Hallo, hier antwortet eine KI."),
        _user("Erste Frage"),
        _user("Nachtrag"),
        _agent("Antwort mit Quelle [Q1] und [Q12]."),
        _user("Noch offen"),
    ]
    messages, request = message_history(history, "Neue Nachricht")
    assert request == "Noch offen\n\nNeue Nachricht"
    assert [type(message) for message in messages] == [ModelRequest, ModelResponse]
    first, second = messages
    assert isinstance(first, ModelRequest)
    assert isinstance(second, ModelResponse)
    assert [part.content for part in first.parts if isinstance(part, UserPromptPart)] == [
        "Erste Frage\n\nNachtrag"
    ]
    # Labels of another run are removed: answers may only cite what this run found.
    assert second.parts == [TextPart("Antwort mit Quelle  und .")]


def test_empty_history() -> None:
    assert message_history([], "Hallo") == ([], "Hallo")


async def test_the_model_sees_the_earlier_messages() -> None:
    seen: list[list[ModelMessage]] = []

    def answer(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        seen.append(messages)
        return ModelResponse(parts=[TextPart("Gern.")])

    triage = Triage(FunctionModel(answer, model_name="test-model"))
    result = await triage.run("Danke", [_user("Frage"), _agent("Antwort")])
    assert result.outcome == "answer"
    texts = [
        part.content
        for message in seen[0]
        for part in message.parts
        if isinstance(part, UserPromptPart | TextPart)
    ]
    assert texts == ["Frage", "Antwort", "Danke"]


# ----- scripted triage ----------------------------------------------------------------


async def test_comment_is_proposed_after_reading_the_ticket() -> None:
    triage = Triage()
    result = await triage.run("Kommentiere T-5001: Wir prüfen das.")
    assert result.outcome == "proposal"
    assert result.proposal is not None
    assert result.proposal.action == "comment_ticket"
    assert result.proposal.args == {"ticket_id": "T-5001", "text": "Wir prüfen das."}
    assert triage.reader.calls == [("mock-tickets", "T-5001")]


async def test_a_question_back_is_answered_with_the_history() -> None:
    triage = Triage()
    first = await triage.run("Bitte setze mein Ticket auf erledigt.")
    assert (first.outcome, first.text) == ("answer", "Testmodell: Um welche Ticketnummer geht es?")
    history = [_user("Bitte setze mein Ticket auf erledigt."), _agent(first.text or "")]
    second = await triage.run("T-5001", history)
    assert second.proposal is not None
    assert second.proposal.action == "set_ticket_status"
    assert second.proposal.args == {"ticket_id": "T-5001", "status": "closed"}


DONE_COMMENT = [
    _user("Kommentiere T-5008: Test aus Slack"),
    _agent("Mein Vorschlag: Ticket T-5008 kommentieren: „Test aus Slack“."),
    _agent("Erledigt: Ticket T-5008 kommentieren: „Test aus Slack“ (Ticket T-5008)."),
]


async def test_a_finished_request_does_not_decide_the_next_one() -> None:
    """Found in the Slack test: a reply in the thread got the comment of the request before."""
    triage = Triage()
    first = await triage.run("Weise T-5008 zu", DONE_COMMENT)
    assert (first.outcome, first.text) == (
        "answer",
        "Testmodell: Wem soll ich das Ticket zuweisen?",
    )
    history = [*DONE_COMMENT, _user("Weise T-5008 zu"), _agent(first.text or "")]
    second = await triage.run("an support-1", history)
    assert second.proposal is not None
    assert second.proposal.action == "assign_ticket"
    assert second.proposal.args == {"ticket_id": "T-5008", "assignee_name": "support-1"}


async def test_a_new_request_after_a_finished_one_stands_alone() -> None:
    result = await Triage().run("Der Drucker druckt nicht.", DONE_COMMENT)
    assert result.proposal is not None
    assert result.proposal.action == "create_ticket"
    assert result.proposal.args["subject"] == "Der Drucker druckt nicht."


async def test_several_questions_back_complete_one_request() -> None:
    triage = Triage()
    history = [_user("Weise mein Ticket zu"), _agent("Testmodell: Um welche Ticketnummer geht es?")]
    first = await triage.run("T-5001", history)
    assert first.text == "Testmodell: Wem soll ich das Ticket zuweisen?"
    history += [_user("T-5001"), _agent(first.text or "")]
    second = await triage.run("an support-2", history)
    assert second.proposal is not None
    assert second.proposal.args == {"ticket_id": "T-5001", "assignee_name": "support-2"}


async def test_assignment_names_the_person_only() -> None:
    result = await Triage().run("Weise T-5001 an support-2 zu.")
    assert result.proposal is not None
    assert result.proposal.action == "assign_ticket"
    # The id comes from the configured list when the approval is created, never from the model.
    assert result.proposal.args == {"ticket_id": "T-5001", "assignee_name": "support-2"}


async def test_the_ticket_is_read_from_the_configured_system() -> None:
    triage = Triage(ticket_system="jira")
    await triage.run("Kommentiere SCRUM-6: Danke.")
    assert triage.reader.calls == [("jira", "SCRUM-6")]


@pytest.mark.parametrize(
    "request_text",
    ["Ich möchte mit einem Menschen sprechen.", "Gibt es dazu eine Regel?"],
)
async def test_hand_over_ends_the_run_with_its_reason(request_text: str) -> None:
    triage = Triage()
    result = await triage.run(request_text)
    assert (result.outcome, result.code) == ("needs_human", "agent_handover")
    assert result.text is not None
    assert result.text.startswith("Testmodell:")
    assert ("tool", "hand_over") in [(step.kind, step.tool) for step in triage.steps]


async def test_a_new_ticket_is_still_possible() -> None:
    result = await Triage().run("Der Drucker im Lager druckt nicht.")
    assert result.proposal is not None
    assert result.proposal.action == "create_ticket"


async def test_the_support_task_keeps_its_single_write_tool() -> None:
    def comment(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        names = sorted(tool.name for tool in info.function_tools + info.output_tools)
        return ModelResponse(parts=[TextPart(",".join(names))])

    reader, model = FakeReader(), FunctionModel(comment, model_name="test-model")

    @asynccontextmanager
    async def open_reader(_settings: Settings) -> AsyncIterator[Any]:
        yield reader

    settings = Settings(app_env="test", agent_model_mode="scripted")
    client = PydanticModelClient(settings, lambda _s, _t: model, open_reader)

    async def record(_step: AgentStep) -> None:
        return None

    support = await client.run("support", "x", record, AgentAccess())
    triage = await client.run("triage", "x", record, AgentAccess())
    assert "comment_ticket" not in (support.text or "")
    assert "hand_over" not in (support.text or "")
    for name in ("comment_ticket", "set_ticket_status", "assign_ticket", "hand_over"):
        assert name in (triage.text or "")


# ----- daily cost limit ---------------------------------------------------------------


def _counting_model() -> tuple[FunctionModel, list[int]]:
    calls: list[int] = []

    def answer(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        calls.append(1)
        return ModelResponse(parts=[TextPart("Antwort")])

    return FunctionModel(answer, model_name="test-model"), calls


def _bedrock(**changes: Any) -> dict[str, Any]:
    return {"agent_model_mode": "bedrock", "agent_daily_cost_limit_usd": Decimal("1.00")} | changes


def _costs(priced: str = "0", output_tokens: int = 0, unmeasured: int = 0) -> DayCosts:
    return DayCosts(
        priced_usd=Decimal(priced),
        unpriced_input_tokens=0,
        unpriced_output_tokens=output_tokens,
        unmeasured_calls=unmeasured,
    )


@pytest.mark.parametrize(
    ("costs", "reached"),
    [
        (_costs(), False),
        (_costs("0.99"), False),
        (_costs("1.00"), True),
        # 100,000 output tokens at 5.50 USD per million are 0.55 USD, plus 0.50 known.
        (_costs("0.50", output_tokens=100_000), True),
        (_costs(unmeasured=1), True),
    ],
    ids=str,
)
async def test_the_limit_stops_the_model_call(costs: DayCosts, *, reached: bool) -> None:
    model, calls = _counting_model()
    triage = Triage(model, **_bedrock())
    triage.costs = costs
    result = await triage.run("Hallo")
    if reached:
        assert (result.outcome, result.code) == ("needs_human", "daily_limit_reached")
        assert calls == []
    else:
        assert result.outcome == "answer"
        assert calls == [1]


async def test_the_limit_does_not_apply_to_the_test_model() -> None:
    model, calls = _counting_model()
    triage = Triage(model, agent_daily_cost_limit_usd=Decimal("0.01"))
    triage.costs = _costs("5")
    assert (await triage.run("Hallo")).outcome == "answer"
    assert calls == [1]


def test_the_estimate_uses_the_fallback_prices() -> None:
    settings = Settings()
    costs = DayCosts(
        priced_usd=Decimal("0.10"),
        unpriced_input_tokens=1_000_000,
        unpriced_output_tokens=200_000,
        unmeasured_calls=0,
    )
    assert day_estimate(costs, settings) == Decimal("0.10") + Decimal("1.10") + Decimal("1.10")


def test_a_limit_needs_the_costs_of_the_day() -> None:
    settings = Settings(
        app_env="test", agent_model_mode="scripted", agent_daily_cost_limit_usd=Decimal(1)
    )
    with pytest.raises(AgentConfigurationError):
        PydanticModelClient(settings)


@pytest.mark.parametrize(
    ("changes", "allowed"),
    [
        ({"agent_model_mode": "scripted"}, True),
        ({"agent_model_mode": "bedrock"}, False),
        (_bedrock(agent_daily_cost_limit_usd=Decimal(0)), False),
        (_bedrock(agent_fallback_output_usd_per_mtok=Decimal(0)), False),
        (_bedrock(), True),
    ],
    ids=str,
)
def test_bedrock_needs_a_daily_limit(changes: dict[str, Any], *, allowed: bool) -> None:
    settings = Settings().model_copy(update=changes)
    if allowed:
        check_cost_limit(settings)
    else:
        with pytest.raises(AgentConfigurationError):
            check_cost_limit(settings)


async def test_the_model_writes_the_reason_and_asks_only_for_required_values() -> None:
    """Found in the Bedrock test on 2026-12-02: the model asked for a reason and a contact."""
    seen: list[str] = []

    def answer(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions or "")
        return ModelResponse(parts=[TextPart("Gern.")])

    await Triage(FunctionModel(answer, model_name="test-model")).run("Hallo")
    (instructions,) = seen
    for rule in (
        "Die Begründung schreibst du selbst aus der Anfrage; frage nie danach.",
        "Optionale Angaben wie den Kontakt lässt du leer, wenn sie fehlen.",
        "Betreff und Beschreibung eines neuen Tickets formulierst du selbst aus der Anfrage.",
        "übernimm ihn wörtlich, auch wenn es ähnliche Kommentare schon gibt",
        "schlage ihn trotzdem vor und nenne die Abweichung in `reason`",
        "setze es in einen Codeblock",
        "Zuweisen nur an: support-1, support-2.",
    ):
        assert rule in instructions


def test_triage_has_its_own_model_setting() -> None:
    haiku_45 = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
    settings = Settings(bedrock_model_triage=haiku_45)
    assert model_id_for(settings, "triage") == haiku_45
    assert model_id_for(settings, "support") == settings.bedrock_model


def test_an_empty_limit_from_compose_means_no_limit() -> None:
    assert Settings(agent_daily_cost_limit_usd="").agent_daily_cost_limit_usd is None  # type: ignore[arg-type]
    assert Settings(agent_daily_cost_limit_usd="2.50").agent_daily_cost_limit_usd == Decimal("2.50")  # type: ignore[arg-type]


# ----- values an admin changes while the API runs (decision 0046) ------------------------


async def test_changed_values_apply_to_the_next_run_without_a_new_client() -> None:
    """The limit and the names come from `current` at every run, not from the start values."""
    seen: list[str] = []
    calls: list[int] = []

    def answer(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions or "")
        calls.append(1)
        return ModelResponse(parts=[TextPart("Gern.")])

    start = Settings(app_env="test", **_bedrock())

    class Now:
        settings: ClassVar[Settings] = start
        names: ClassVar[list[str]] = ["Anna"]

    async def current() -> Settings:
        return Now.settings

    async def names() -> list[str]:
        return Now.names

    async def spent() -> DayCosts:
        return _costs("0.60")

    triage = Triage()
    client = PydanticModelClient(
        start,
        lambda _settings, _task: FunctionModel(answer, model_name="test-model"),
        triage._open,
        spent_today=spent,
        current=current,
        current_assignees=names,
    )
    first = await client.run("triage", "Hallo", triage._record, AgentAccess())
    assert first.outcome == "answer"
    assert "Zuweisen nur an: Anna." in seen[-1]

    Now.names = ["Anna", "Ben"]
    second = await client.run("triage", "Hallo", triage._record, AgentAccess())
    assert second.outcome == "answer"
    assert "Zuweisen nur an: Anna, Ben." in seen[-1]

    # Below what was spent today: the next run stops before the model call.
    Now.settings = start.model_copy(update={"agent_daily_cost_limit_usd": Decimal("0.50")})
    third = await client.run("triage", "Hallo", triage._record, AgentAccess())
    assert (third.outcome, third.code) == ("needs_human", "daily_limit_reached")
    assert calls == [1, 1]
