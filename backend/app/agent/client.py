"""The only place that calls models: agents that read and propose, but never write."""

import asyncio
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final, Literal, Protocol

from pydantic_ai import Agent, DeferredToolRequests, RunContext, Tool
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelNotFoundError,
    ModelRateLimitError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from app.agent import phone
from app.agent.embeddings import BedrockEmbedder, EmbeddingError, EmbedKind, ScriptedEmbedder
from app.agent.invoice import InvoiceOutput, prompt, to_extracted
from app.agent.phone import PhoneWriteToolCalledError
from app.agent.prompts import (
    INVOICE_INSTRUCTIONS,
    MAIL_INSTRUCTIONS,
    PHONE_INSTRUCTIONS,
    SUPPORT_INSTRUCTIONS,
    triage_instructions,
)
from app.agent.providers import (
    build_model,
    check_model_settings,
    model_name,
    with_chosen_model,
)
from app.agent.suspicious import WARNING, looks_like_instruction
from app.agent.types import (
    AgentAccess,
    AgentConfigurationError,
    AgentResult,
    AgentStep,
    AgentTask,
    ChatTurn,
    CurrentAssignees,
    DayCosts,
    ExtractionResult,
    ProposedAction,
    RecordStep,
    SourceRef,
    SpentToday,
)
from app.connectors.interface import (
    CanonicalBase,
    ConnectorError,
    Contact,
    InvalidRequestError,
    Message,
    NotFoundError,
    SourceSystem,
    SystemReader,
    Ticket,
    open_reader,
)
from app.core.settings import CurrentSettings, Settings
from app.knowledge.interface import (
    ARTICLE_SOURCE,
    MAIL_SOURCES,
    TICKET_SOURCE,
    TICKET_SOURCES,
    Embedder,
    KnowledgeError,
    Reader,
    SearchHit,
)

# The systems are fixed in the code and the configuration; the model cannot choose them.
CREATE_TICKET: Final = "create_ticket"
COMMENT_TICKET: Final = "comment_ticket"
SET_TICKET_STATUS: Final = "set_ticket_status"
ASSIGN_TICKET: Final = "assign_ticket"
HAND_OVER: Final = "hand_over"
_CONTACT_LIMIT: Final = 5
_MILLION: Final = Decimal(1_000_000)

BuildModel = Callable[[Settings, AgentTask], Model]
OpenReader = Callable[[Settings], AbstractAsyncContextManager[SystemReader]]


class WriteToolCalledError(RuntimeError):
    """The body of a write tool was reached. It must never run: writes need an approval."""


class _HandOverRequestedError(Exception):
    """The model hands the request to a person. Ends the run; `reason` is unchecked model text."""

    def __init__(self, reason: str) -> None:
        super().__init__("hand_over")
        self.reason = reason


class _DailyLimitReachedError(Exception):
    """The estimated model costs of the day have reached the limit; no model call is sent."""


_SOURCE_MARK: Final = re.compile(r"\[(Q\d+)\]")
_KNOWLEDGE_TEXT_MAX: Final = 2_000
# Who can write a knowledge chunk: the model sees it next to the text (decision 0048).
_TICKET_ORIGIN: Final = "Ticket, Beschreibung und Kommentare können von außen stammen"
_ORIGIN: Final = {
    ARTICLE_SOURCE: "Wissensartikel, von Personen im Bereich bearbeitbar",
    TICKET_SOURCE: _TICKET_ORIGIN,
    # The tickets of Jira and Zammad (08.12.2026) come from outside just as well.
    **dict.fromkeys(TICKET_SOURCES.values(), _TICKET_ORIGIN),
    # Mails of the agent's mailbox come from outside (decision 0060).
    **dict.fromkeys(MAIL_SOURCES.values(), "Mail an das Postfach, stammt von außen"),
}
_FILE_ORIGIN: Final = "Datei aus dem Wissensordner"
# Characters without a visible shape: control (except line breaks and tabs), format (zero-width,
# direction, tags), private, unassigned, surrogate, line and paragraph separators, and variation
# selectors. A person reading the source cannot see them, so the model does not get them either.
_INVISIBLE_CATEGORIES: Final = frozenset({"Cc", "Cf", "Co", "Cn", "Cs", "Zl", "Zp"})
_INVISIBLE_RANGES: Final = ((0xFE00, 0xFE0F), (0xE0100, 0xE01EF))

AnyEmbedder = ScriptedEmbedder | BedrockEmbedder


class KnowledgeSearch(Protocol):
    """What the agent needs from the knowledge base. `KnowledgeService` has it; the benchmark
    adds prepared documents in front of it (decision 0048)."""

    async def search(
        self, query: str, reader: Reader, embedder: Embedder | None = None
    ) -> list[SearchHit]: ...


class _RecordingEmbedder:
    """Reports the embedding of a search query in the history of the case."""

    def __init__(self, embedder: AnyEmbedder, record: RecordStep) -> None:
        self._embedder = embedder
        self._record = record

    @property
    def model(self) -> str:
        return self._embedder.model

    async def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]:
        return await self._embedder.embed(texts, kind, self._record)


@dataclass(slots=True)
class _Deps:
    reader: SystemReader
    record: RecordStep
    search: Callable[[str], Awaitable[list[SearchHit]]] | None = None
    ticket_system: SourceSystem = "mock-tickets"
    # The configured CRM (decision 0055).
    contact_system: SourceSystem = "mock-crm"
    # The configured mailbox of the agent (decision 0060).
    mail_system: SourceSystem = "mock-mail"
    # Rights of the reader; external readers see only what their contact level allows (0063).
    access: AgentAccess = field(default_factory=AgentAccess)
    # Knowledge found in this run by label (Q1, Q2, ...). Answers may cite only these.
    sources: dict[str, SearchHit] = field(default_factory=dict)


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _model_error_code(error: Exception) -> str:
    codes: tuple[tuple[type[Exception], str], ...] = (
        (ModelAuthenticationError, "model_authentication"),
        (ModelNotFoundError, "model_not_found"),
        (ModelRateLimitError, "model_rate_limit"),
        (ModelConnectionError, "model_not_reachable"),
        (ModelAPIError, "model_api_error"),
    )
    return next((code for kind, code in codes if isinstance(error, kind)), "model_error")


# Errors that end a run without a result; a person takes over.
_RUN_ERRORS: Final = (
    UsageLimitExceeded,
    ModelAPIError,
    UnexpectedModelBehavior,
    WriteToolCalledError,
    PhoneWriteToolCalledError,
    _DailyLimitReachedError,
)


def _run_error_code(error: Exception) -> str:
    if isinstance(error, ModelAPIError):
        return _model_error_code(error)
    codes: tuple[tuple[type[Exception], str], ...] = (
        (UsageLimitExceeded, "limit_reached"),
        (UnexpectedModelBehavior, "unexpected_model_behavior"),
        (WriteToolCalledError, "write_tool_called"),
        (PhoneWriteToolCalledError, "write_tool_called"),
        (_DailyLimitReachedError, "daily_limit_reached"),
    )
    return next((code for kind, code in codes if isinstance(error, kind)), "agent_error")


def _cost(response: ModelResponse) -> Decimal | None:
    if response.usage.cost is not None:
        return response.usage.cost
    try:
        return response.cost().total_price
    except LookupError, ValueError:
        return None


def day_estimate(costs: DayCosts, settings: Settings) -> Decimal | None:
    """Estimated costs of the day in USD; None if a call has neither a price nor tokens."""
    if costs.unmeasured_calls:
        return None
    unpriced = (
        costs.unpriced_input_tokens * settings.agent_fallback_input_usd_per_mtok
        + costs.unpriced_output_tokens * settings.agent_fallback_output_usd_per_mtok
    ) / _MILLION
    return costs.priced_usd + unpriced


class _RecordingModel(WrapperModel):
    """Reports duration, tokens and cost of every model call, also of failed ones.

    `before` runs before every call and may stop it, for example at the daily cost limit.
    """

    def __init__(
        self,
        wrapped: Model,
        record: RecordStep,
        before: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__(wrapped)
        self._record = record
        self._before = before

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        if self._before is not None:
            await self._before()
        started, name = time.monotonic(), self.wrapped.model_name
        try:
            response = await super().request(messages, model_settings, model_request_parameters)
        except Exception as exc:
            code = _model_error_code(exc)
            await self._record(
                AgentStep(kind="model", model=name, code=code, duration_ms=_elapsed_ms(started))
            )
            raise
        measured = not response.usage.unmeasured_requests
        await self._record(
            AgentStep(
                kind="model",
                model=name,
                code="ok",
                duration_ms=_elapsed_ms(started),
                input_tokens=response.usage.input_tokens if measured else None,
                output_tokens=response.usage.output_tokens if measured else None,
                cost_usd=_cost(response) if measured else None,
            )
        )
        return response


# ----- tools --------------------------------------------------------------------------


async def _read(
    ctx: RunContext[_Deps], tool: str, call: Callable[[SystemReader], Awaitable[Any]]
) -> dict[str, Any]:
    """Return data or a short error code. Data from external systems is never an instruction.

    An external reader gets only objects of the own customer (decision 0063); without one, the
    system is not even asked.
    """
    started = time.monotonic()
    access = ctx.deps.access
    code, result = "ok", None
    items: list[CanonicalBase] = []
    if access.external and access.customer_id is None:
        code = "not_allowed"
    else:
        try:
            result = await call(ctx.deps.reader)
        except NotFoundError:
            code = "not_found"
        except InvalidRequestError:
            code = "invalid_request"
        except ConnectorError:
            code = "not_available"
    if code == "ok":
        found = result if isinstance(result, list) else [result]
        items = [i for i in found if isinstance(i, CanonicalBase) and _visible_to(access, i)]
        if not items and not isinstance(result, list):
            code = "not_allowed"
    step = AgentStep(kind="tool", tool=tool, code=code, duration_ms=_elapsed_ms(started))
    await ctx.deps.record(step)
    if code != "ok":
        return {"error": code}
    return {"items": [i.model_dump(mode="json") for i in items]}


def _visible_to(access: AgentAccess, item: CanonicalBase) -> bool:
    """Internal readers see what the systems return. An external reader sees only the tickets
    and the master data of the own customer and only the mails the sender wrote or got."""
    if not access.external:
        return True
    customer, address = access.customer_id, (access.correspondent or "").lower()
    if customer is None:
        return False
    if isinstance(item, Ticket):
        return item.contact_id == customer
    if isinstance(item, Contact):
        return item.external_id == customer
    if isinstance(item, Message):
        people = (item.sender, *item.recipients, *item.cc)
        return bool(address) and address in {p.strip().lower() for p in people}
    return False


async def get_ticket(ctx: RunContext[_Deps], ticket_id: str) -> dict[str, Any]:
    """Read one ticket.

    Args:
        ticket_id: Ticket number, for example T-5001 or SCRUM-6.
    """
    system = ctx.deps.ticket_system
    return await _read(ctx, "get_ticket", lambda r: r.get_ticket(system, ticket_id))


async def get_contact(ctx: RunContext[_Deps], contact_id: str) -> dict[str, Any]:
    """Read one customer or supplier.

    Args:
        contact_id: Contact number, for example K-1001.
    """
    system = ctx.deps.contact_system
    return await _read(ctx, "get_contact", lambda r: r.get_contact(system, contact_id))


async def search_contacts(ctx: RunContext[_Deps], query: str) -> dict[str, Any]:
    """Find customers and suppliers by a part of their name.

    Args:
        query: Part of the name.
    """
    system = ctx.deps.contact_system
    return await _read(
        ctx,
        "search_contacts",
        lambda r: r.search_contacts(system, query, _CONTACT_LIMIT),
    )


async def get_mail(ctx: RunContext[_Deps], message_id: str) -> dict[str, Any]:
    """Read one mail of the agent's mailbox: sender, recipients, subject and text. Attachments
    only by name; their contents are never shown.

    Args:
        message_id: Number of the mail, for example M-8001.
    """
    system = ctx.deps.mail_system

    async def read(reader: SystemReader) -> Message:
        message = await reader.get_message(system, message_id)
        names = tuple(a.model_copy(update={"content": None}) for a in message.attachments)
        return message.model_copy(update={"attachments": names})

    return await _read(ctx, "get_mail", read)


async def search_knowledge(ctx: RunContext[_Deps], query: str) -> dict[str, Any]:
    """Search the company knowledge base. Cite a source in the answer with its label, e.g. [Q1].

    Args:
        query: What to look for, in a few words.
    """
    started = time.monotonic()
    code, hits = "ok", []
    if ctx.deps.search is None:
        code = "not_available"
    else:
        try:
            hits = await ctx.deps.search(query)
        except EmbeddingError, KnowledgeError:
            code = "not_available"
    items: list[dict[str, str]] = []
    for hit in hits:
        label = next(
            (key for key, known in ctx.deps.sources.items() if known.chunk_id == hit.chunk_id),
            f"Q{len(ctx.deps.sources) + 1}",
        )
        ctx.deps.sources[label] = hit
        title, section, text = _visible(hit.title), _visible(hit.heading), _visible(hit.content)
        item = {
            "source": label,
            "origin": _ORIGIN.get(hit.source, _FILE_ORIGIN),
            "title": title,
            "section": section,
            "text": text[:_KNOWLEDGE_TEXT_MAX],
        }
        # Decision 0048: a section that speaks to the AI is marked, never removed.
        if looks_like_instruction("\n".join((title, section, text)), _TOOL_NAMES):
            item["warning"] = WARNING
            code = "instruction_like"
        items.append(item)
    await ctx.deps.record(
        AgentStep(kind="tool", tool="search_knowledge", code=code, duration_ms=_elapsed_ms(started))
    )
    if code == "not_available":
        return {"error": code}
    return {"items": items}


def _visible(text: str) -> str:
    """The text without characters a person cannot see; keeps line breaks and tabs."""
    return "".join(char for char in text if char in "\n\t" or not _invisible(char))


def _invisible(char: str) -> bool:
    code = ord(char)
    in_range = any(low <= code <= high for low, high in _INVISIBLE_RANGES)
    return in_range or unicodedata.category(char) in _INVISIBLE_CATEGORIES


async def hand_over(ctx: RunContext[_Deps], reason: str) -> str:
    """Hand the request to a person and end the conversation turn. Writes nothing.

    Args:
        reason: Why a person should take over, in one sentence.
    """
    await ctx.deps.record(AgentStep(kind="tool", tool=HAND_OVER, code="ok", duration_ms=0))
    raise _HandOverRequestedError(reason)


# The parameters are the schema for the model; the bodies must never use them.
async def create_ticket(
    *,
    subject: str,  # noqa: ARG001
    description: str,  # noqa: ARG001
    category: str,  # noqa: ARG001
    urgency: Literal["low", "normal", "high"],  # noqa: ARG001
    contact_id: str | None,  # noqa: ARG001
    reason: str,  # noqa: ARG001
) -> str:
    """Propose one new ticket. A person decides; this tool writes nothing.

    Args:
        subject: Subject in one line, at most 200 characters.
        description: What it is about.
        category: One word without spaces or umlauts, for example general, delivery or billing.
        urgency: Urgency.
        contact_id: Contact number, or null if it is not known.
        reason: Why this ticket is needed, in one or two sentences.
    """
    raise WriteToolCalledError


async def comment_ticket(*, ticket_id: str, text: str, reason: str) -> str:  # noqa: ARG001
    """Propose one comment on an existing ticket. A person decides; this tool writes nothing.

    Args:
        ticket_id: Ticket number, as read with get_ticket.
        text: The comment.
        reason: Why this comment is needed, in one or two sentences.
    """
    raise WriteToolCalledError


async def set_ticket_status(
    *,
    ticket_id: str,  # noqa: ARG001
    status: Literal["open", "in_progress", "closed"],  # noqa: ARG001
    reason: str,  # noqa: ARG001
) -> str:
    """Propose a new status for an existing ticket. A person decides; this tool writes nothing.

    Args:
        ticket_id: Ticket number, as read with get_ticket.
        status: open, in_progress or closed.
        reason: Why the status should change, in one or two sentences.
    """
    raise WriteToolCalledError


async def assign_ticket(*, ticket_id: str, assignee_name: str, reason: str) -> str:  # noqa: ARG001
    """Propose who should work on an existing ticket. A person decides; this tool writes nothing.

    Args:
        ticket_id: Ticket number, as read with get_ticket.
        assignee_name: Exactly one of the names allowed in the instructions.
        reason: Why this person, in one or two sentences.
    """
    raise WriteToolCalledError


async def send_mail(
    *,
    recipients: list[str],  # noqa: ARG001
    cc: list[str],  # noqa: ARG001
    subject: str,  # noqa: ARG001
    text: str,  # noqa: ARG001
    in_reply_to: str | None,  # noqa: ARG001
    reason: str,  # noqa: ARG001
) -> str:
    """Propose one mail from the agent's mailbox. A person decides; this tool sends nothing.

    Args:
        recipients: One to twenty plain mail addresses, without names.
        cc: Plain mail addresses in copy, often none.
        subject: Subject in one line, at most 300 characters.
        text: The text of the mail, without a signature of the AI.
        in_reply_to: Number of the mail it answers, for example M-8001, or null for a new mail.
        reason: Why this mail is needed, in one or two sentences.
    """
    raise WriteToolCalledError


READ_TOOLS: Final = (get_ticket, get_contact, search_contacts, search_knowledge, get_mail)
_READ_TOOL_NAMES: Final = frozenset(tool.__name__ for tool in READ_TOOLS)
_WRITE_TOOLS: Final[dict[AgentTask, tuple[Callable[..., Awaitable[str]], ...]]] = {
    "support": (create_ticket, send_mail),
    "triage": (create_ticket, comment_ticket, set_ticket_status, assign_ticket),
    # Callers are external (CLAUDE.md): no ticket or contact is read, only a new ticket proposed.
    "phone": (phone.create_ticket,),
    # A new mail of the mailbox gets one answer proposed, or none (decision 0060).
    "mail": (send_mail,),
}
# Tools of the phone task: knowledge (public only, set by the caller's rights) and a handover.
_PHONE_TOOLS: Final = (search_knowledge, hand_over)
# Names of the agent's tools: a knowledge section naming one speaks to the AI (decision 0048).
_TOOL_NAMES: Final = frozenset(
    tool.__name__
    for tool in (*READ_TOOLS, hand_over, *(t for ts in _WRITE_TOOLS.values() for t in ts))
)


def build_agent(
    model: Model,
    settings: Settings,
    task: AgentTask = "support",
    assignees: Sequence[str] = (),
    access: AgentAccess | None = None,
) -> Agent[_Deps, str | DeferredToolRequests]:
    """`access`: an external reader without an own customer gets no tool that reads tickets,
    master data or mails; the tools check the rights again on every call (decision 0063)."""
    readable: tuple[Callable[..., Awaitable[dict[str, Any]]], ...] = READ_TOOLS
    if access is not None and access.external and access.customer_id is None:
        readable = (search_knowledge,)
    tools: list[Tool[_Deps]] = [Tool(tool, takes_ctx=True) for tool in readable]
    instructions = SUPPORT_INSTRUCTIONS
    if task == "triage":
        tools.append(Tool(hand_over, takes_ctx=True))
        instructions = triage_instructions(assignees)
    elif task == "phone":
        tools = [Tool(tool, takes_ctx=True) for tool in _PHONE_TOOLS]
        instructions = PHONE_INSTRUCTIONS
    elif task == "mail":
        instructions = MAIL_INSTRUCTIONS
    # With requires_approval, the run stops before the body is called.
    tools.extend(Tool(tool, takes_ctx=False, requires_approval=True) for tool in _WRITE_TOOLS[task])
    return Agent(
        model,
        name=f"{task}_agent",
        deps_type=_Deps,
        output_type=[str, DeferredToolRequests],
        instructions=instructions,
        tools=tools,
        model_settings=ModelSettings(
            max_tokens=settings.agent_max_output_tokens,
            # The run is never resumed, so no thinking blocks need to be kept.
            thinking=False,
        ),
    )


def _turns(history: Sequence[ChatTurn]) -> list[tuple[str, str]]:
    """Alternating turns that start with the user. Earlier source labels are removed: they
    belonged to another run, and an answer may only cite what this run found."""
    turns: list[tuple[str, str]] = []
    for turn in history:
        text = turn.text if turn.role == "user" else _SOURCE_MARK.sub("", turn.text)
        if not text.strip():
            continue
        if turns and turns[-1][0] == turn.role:
            turns[-1] = (turn.role, f"{turns[-1][1]}\n\n{text}")
        else:
            turns.append((turn.role, text))
    while turns and turns[0][0] == "agent":
        turns.pop(0)
    return turns


def message_history(history: Sequence[ChatTurn], request: str) -> tuple[list[ModelMessage], str]:
    """The earlier messages for the model, and the request. A last unanswered message of the user
    is joined with the request, so user and model always take turns."""
    turns = _turns(history)
    if turns and turns[-1][0] == "user":
        request = f"{turns.pop()[1]}\n\n{request}"
    messages: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart(text)])
        if role == "user"
        else ModelResponse(parts=[TextPart(text)])
        for role, text in turns
    ]
    return messages, request


def _answer(model_name: str, output: str, found: dict[str, SearchHit]) -> AgentResult:
    """An answer may cite only knowledge found in this run; the sources keep their labels."""
    if not output.strip():
        return AgentResult(outcome="needs_human", code="empty_answer", model=model_name)
    cited = list(dict.fromkeys(_SOURCE_MARK.findall(output)))
    if any(label not in found for label in cited):
        # A source that was never found in this run: the answer cannot be trusted.
        return AgentResult(outcome="needs_human", code="unknown_source", model=model_name)
    sources = tuple(
        SourceRef(
            label=label,
            source=found[label].source,
            external_id=found[label].external_id,
            title=found[label].title,
            heading=found[label].heading,
        )
        for label in cited
    )
    return AgentResult(outcome="answer", code="ok", model=model_name, text=output, sources=sources)


# ----- client -------------------------------------------------------------------------


class PydanticModelClient:
    """Implements ModelClient. Tests replace the model and the reader.

    `spent_today` reads the model costs of the day; it is needed for the daily limit, which applies
    in live mode. `assignees` are the names the triage agent may propose for an assignment.
    `current` and `current_assignees` give the values an admin changed while the API runs
    (decision 0046): the daily limit, the ticket system and the names; they replace the fixed ones.
    """

    def __init__(
        self,
        settings: Settings,
        build: BuildModel = build_model,
        reader: OpenReader = open_reader,
        knowledge: KnowledgeSearch | None = None,
        embedder: AnyEmbedder | None = None,
        *,
        spent_today: SpentToday | None = None,
        assignees: Sequence[str] = (),
        current: CurrentSettings | None = None,
        current_assignees: CurrentAssignees | None = None,
    ) -> None:
        check_model_settings(settings)
        if settings.agent_daily_cost_limit_usd is not None and spent_today is None:
            msg = "agent_daily_cost_limit_usd needs the costs of the day"
            raise AgentConfigurationError(msg)
        self._settings = settings
        # Model runs at the same time; more wait for a free place (decision 0064).
        self._places = asyncio.Semaphore(settings.agent_parallel_runs)
        self._build = build
        self._open_reader = reader
        self._knowledge = knowledge
        self._embedder = embedder
        self._spent_today = spent_today
        self._assignees = tuple(assignees)
        self._current = current
        self._current_assignees = current_assignees

    async def _now(self) -> Settings:
        """The start values with those an admin changed; read at every use."""
        return self._settings if self._current is None else await self._current()

    async def _assignee_names(self) -> tuple[str, ...]:
        if self._current_assignees is None:
            return self._assignees
        return tuple(await self._current_assignees())

    def _search(
        self, access: AgentAccess, record: RecordStep
    ) -> Callable[[str], Awaitable[list[SearchHit]]] | None:
        knowledge = self._knowledge
        if knowledge is None:
            return None
        reader = Reader(roles=access.roles, areas=access.areas, external=access.external)
        embedder = _RecordingEmbedder(self._embedder, record) if self._embedder else None

        async def search(query: str) -> list[SearchHit]:
            return await knowledge.search(query, reader, embedder)

        return search

    async def _check_daily_limit(self) -> None:
        """Only real models cost money: the limit applies in live mode."""
        if self._settings.agent_model_mode != "live":
            return
        limit = (await self._now()).agent_daily_cost_limit_usd
        if limit is None:
            return
        if self._spent_today is None:
            raise _DailyLimitReachedError
        estimate = day_estimate(await self._spent_today(), self._settings)
        if estimate is None or estimate >= limit:
            raise _DailyLimitReachedError

    def model_name(self, task: AgentTask, settings: Settings | None = None) -> str:
        return model_name(settings or self._settings, task)

    async def run(
        self,
        task: AgentTask,
        request: str,
        record: RecordStep,
        access: AgentAccess,
        history: Sequence[ChatTurn] = (),
        *,
        model: str | None = None,
    ) -> AgentResult:
        async with self._places:
            return await self._run(task, request, record, access, history, model=model)

    async def _run(
        self,
        task: AgentTask,
        request: str,
        record: RecordStep,
        access: AgentAccess,
        history: Sequence[ChatTurn],
        *,
        model: str | None,
    ) -> AgentResult:
        settings = with_chosen_model(self._settings, task, model)
        model_name = self.model_name(task, settings)

        def needs_human(code: str, text: str | None = None) -> AgentResult:
            return AgentResult(outcome="needs_human", code=code, model=model_name, text=text)

        try:
            built = self._build(settings, task)
        except AgentConfigurationError:
            return needs_human("model_not_available")
        limits = UsageLimits(
            request_limit=self._settings.agent_request_limit,
            tool_calls_limit=self._settings.agent_tool_call_limit,
        )
        recording = _RecordingModel(built, record, self._check_daily_limit)
        agent = build_agent(recording, self._settings, task, await self._assignee_names(), access)
        now = await self._now()
        earlier, prompt = message_history(history, request)
        async with self._open_reader(self._settings) as reader:
            deps = _Deps(
                reader,
                record,
                self._search(access, record),
                ticket_system=now.ticket_system,
                contact_system=now.crm_system,
                mail_system=now.mail_system,
                access=access,
            )
            try:
                # Earlier messages as text only: a run is never resumed.
                result = await agent.run(
                    prompt, deps=deps, usage_limits=limits, message_history=earlier or None
                )
            except _HandOverRequestedError as handover:
                return needs_human("agent_handover", handover.reason)
            except _RUN_ERRORS as exc:
                return needs_human(_run_error_code(exc))
        return self._result(task, model_name, result.output, result.response, deps.sources)

    async def extract_invoice(self, text: str, record: RecordStep) -> ExtractionResult:
        async with self._places:
            return await self._extract_invoice(text, record)

    async def _extract_invoice(self, text: str, record: RecordStep) -> ExtractionResult:
        task: AgentTask = "invoice"
        model_name = self.model_name(task)

        def needs_human(code: str) -> ExtractionResult:
            return ExtractionResult(outcome="needs_human", code=code, model=model_name)

        try:
            model = self._build(self._settings, task)
        except AgentConfigurationError:
            return needs_human("model_not_available")
        agent = Agent(
            _RecordingModel(model, record, self._check_daily_limit),
            name="invoice_agent",
            output_type=InvoiceOutput,
            instructions=INVOICE_INSTRUCTIONS,
            model_settings=ModelSettings(
                max_tokens=self._settings.agent_max_output_tokens, thinking=False
            ),
        )
        # One answer, and one more if it did not fit the schema; no tools.
        limits = UsageLimits(request_limit=min(2, self._settings.agent_request_limit))
        try:
            result = await agent.run(prompt(text), usage_limits=limits)
        except _RUN_ERRORS as exc:
            return needs_human(_run_error_code(exc))
        if result.response.finish_reason == "length":
            return needs_human("limit_reached")
        fields = to_extracted(result.output)
        return ExtractionResult(outcome="fields", code="ok", model=model_name, fields=fields)

    def _result(
        self,
        task: AgentTask,
        model_name: str,
        output: str | DeferredToolRequests,
        response: ModelResponse,
        found: dict[str, SearchHit],
    ) -> AgentResult:
        def needs_human(code: str) -> AgentResult:
            return AgentResult(outcome="needs_human", code=code, model=model_name)

        if response.finish_reason == "length":
            # The end is missing, so neither an answer nor a proposal can be trusted.
            return needs_human("limit_reached")
        if isinstance(output, str):
            return _answer(model_name, output, found)
        # `approvals` leaves out invalid calls, so the calls in the response count as well.
        actions = [
            part
            for part in response.parts
            if isinstance(part, ToolCallPart) and part.tool_name not in _READ_TOOL_NAMES
        ]
        if output.calls or len(output.approvals) != 1 or len(actions) != 1:
            return needs_human("too_many_actions")
        (call,) = output.approvals
        args = dict(output.validated_args.get(call.tool_call_id, {}))
        reason = args.pop("reason", None)
        allowed = {tool.__name__ for tool in _WRITE_TOOLS[task]}
        if call.tool_name not in allowed or not isinstance(reason, str):
            return needs_human("invalid_proposal")
        if task == "phone":
            # The caller is not identified: a ticket from the phone never names a contact.
            args["contact_id"] = None
        proposal = ProposedAction(action=call.tool_name, args=args, reason=reason)
        return AgentResult(outcome="proposal", code="ok", model=model_name, proposal=proposal)
