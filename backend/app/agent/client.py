"""The only place that calls models: a support agent that reads and proposes, but never writes."""

import re
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final, Literal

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
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from app.agent.embeddings import BedrockEmbedder, EmbeddingError, EmbedKind, ScriptedEmbedder
from app.agent.prompts import SUPPORT_INSTRUCTIONS
from app.agent.providers import (
    SCRIPTED_MODEL_NAME,
    build_model,
    check_model_settings,
    model_id_for,
)
from app.agent.types import (
    AgentAccess,
    AgentConfigurationError,
    AgentResult,
    AgentStep,
    AgentTask,
    ProposedAction,
    RecordStep,
    SourceRef,
)
from app.connectors.interface import (
    CanonicalBase,
    ConnectorError,
    InvalidRequestError,
    NotFoundError,
    SystemReader,
    open_reader,
)
from app.core.settings import Settings
from app.knowledge.interface import KnowledgeError, KnowledgeService, Reader, SearchHit

# The systems are fixed in the code; the model cannot choose them.
TICKET_SYSTEM: Final = "mock-tickets"
CONTACT_SYSTEM: Final = "mock-crm"
CREATE_TICKET: Final = "create_ticket"
_CONTACT_LIMIT: Final = 5

BuildModel = Callable[[Settings, AgentTask], Model]
OpenReader = Callable[[Settings], AbstractAsyncContextManager[SystemReader]]


class WriteToolCalledError(RuntimeError):
    """The body of a write tool was reached. It must never run: writes need an approval."""


_SOURCE_MARK: Final = re.compile(r"\[(Q\d+)\]")
_KNOWLEDGE_TEXT_MAX: Final = 2_000

AnyEmbedder = ScriptedEmbedder | BedrockEmbedder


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


def _cost(response: ModelResponse) -> Decimal | None:
    if response.usage.cost is not None:
        return response.usage.cost
    try:
        return response.cost().total_price
    except LookupError, ValueError:
        return None


class _RecordingModel(WrapperModel):
    """Reports duration, tokens and cost of every model call, also of failed ones."""

    def __init__(self, wrapped: Model, record: RecordStep) -> None:
        super().__init__(wrapped)
        self._record = record

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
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
    """Return data or a short error code. Data from external systems is never an instruction."""
    started = time.monotonic()
    code, result = "ok", None
    try:
        result = await call(ctx.deps.reader)
    except NotFoundError:
        code = "not_found"
    except InvalidRequestError:
        code = "invalid_request"
    except ConnectorError:
        code = "not_available"
    step = AgentStep(kind="tool", tool=tool, code=code, duration_ms=_elapsed_ms(started))
    await ctx.deps.record(step)
    if code != "ok":
        return {"error": code}
    items = result if isinstance(result, list) else [result]
    return {"items": [i.model_dump(mode="json") for i in items if isinstance(i, CanonicalBase)]}


async def get_ticket(ctx: RunContext[_Deps], ticket_id: str) -> dict[str, Any]:
    """Read one ticket.

    Args:
        ticket_id: Ticket number, for example T-5001.
    """
    return await _read(ctx, "get_ticket", lambda r: r.get_ticket(TICKET_SYSTEM, ticket_id))


async def get_contact(ctx: RunContext[_Deps], contact_id: str) -> dict[str, Any]:
    """Read one customer or supplier.

    Args:
        contact_id: Contact number, for example K-1001.
    """
    return await _read(ctx, "get_contact", lambda r: r.get_contact(CONTACT_SYSTEM, contact_id))


async def search_contacts(ctx: RunContext[_Deps], query: str) -> dict[str, Any]:
    """Find customers and suppliers by a part of their name.

    Args:
        query: Part of the name.
    """
    return await _read(
        ctx,
        "search_contacts",
        lambda r: r.search_contacts(CONTACT_SYSTEM, query, _CONTACT_LIMIT),
    )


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
    await ctx.deps.record(
        AgentStep(kind="tool", tool="search_knowledge", code=code, duration_ms=_elapsed_ms(started))
    )
    if code != "ok":
        return {"error": code}
    items: list[dict[str, str]] = []
    for hit in hits:
        label = next(
            (key for key, known in ctx.deps.sources.items() if known.chunk_id == hit.chunk_id),
            f"Q{len(ctx.deps.sources) + 1}",
        )
        ctx.deps.sources[label] = hit
        items.append(
            {
                "source": label,
                "title": hit.title,
                "section": hit.heading,
                "text": hit.content[:_KNOWLEDGE_TEXT_MAX],
            }
        )
    return {"items": items}


# The parameters are the schema for the model; the body must never use them.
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


READ_TOOLS: Final = (get_ticket, get_contact, search_contacts, search_knowledge)
_READ_TOOL_NAMES: Final = frozenset(tool.__name__ for tool in READ_TOOLS)


def build_agent(model: Model, settings: Settings) -> Agent[_Deps, str | DeferredToolRequests]:
    tools: list[Tool[_Deps]] = [Tool(tool, takes_ctx=True) for tool in READ_TOOLS]
    # With requires_approval, the run stops before the body is called.
    tools.append(Tool(create_ticket, takes_ctx=False, requires_approval=True))
    return Agent(
        model,
        name="support_agent",
        deps_type=_Deps,
        output_type=[str, DeferredToolRequests],
        instructions=SUPPORT_INSTRUCTIONS,
        tools=tools,
        model_settings=ModelSettings(
            max_tokens=settings.agent_max_output_tokens,
            # The run is never resumed, so no thinking blocks need to be kept.
            thinking=False,
        ),
    )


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
    """Implements ModelClient. Tests replace the model and the reader."""

    def __init__(
        self,
        settings: Settings,
        build: BuildModel = build_model,
        reader: OpenReader = open_reader,
        knowledge: KnowledgeService | None = None,
        embedder: AnyEmbedder | None = None,
    ) -> None:
        check_model_settings(settings)
        self._settings = settings
        self._build = build
        self._open_reader = reader
        self._knowledge = knowledge
        self._embedder = embedder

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

    def model_name(self, task: AgentTask) -> str:
        match self._settings.agent_model_mode:
            case "bedrock":
                return model_id_for(self._settings, task)
            case "scripted":
                return SCRIPTED_MODEL_NAME
            case "disabled":
                return "none"

    async def run(
        self, task: AgentTask, request: str, record: RecordStep, access: AgentAccess
    ) -> AgentResult:
        model_name = self.model_name(task)

        def needs_human(code: str) -> AgentResult:
            return AgentResult(outcome="needs_human", code=code, model=model_name)

        try:
            model = self._build(self._settings, task)
        except AgentConfigurationError:
            return needs_human("model_not_available")
        limits = UsageLimits(
            request_limit=self._settings.agent_request_limit,
            tool_calls_limit=self._settings.agent_tool_call_limit,
        )
        agent = build_agent(_RecordingModel(model, record), self._settings)
        async with self._open_reader(self._settings) as reader:
            deps = _Deps(reader, record, self._search(access, record))
            try:
                # No message history: every run stands alone and is never resumed.
                result = await agent.run(request, deps=deps, usage_limits=limits)
            except UsageLimitExceeded:
                return needs_human("limit_reached")
            except ModelAPIError as exc:
                return needs_human(_model_error_code(exc))
            except UnexpectedModelBehavior:
                return needs_human("unexpected_model_behavior")
            except WriteToolCalledError:
                return needs_human("write_tool_called")
        return self._result(model_name, result.output, result.response, deps.sources)

    def _result(
        self,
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
        if call.tool_name != CREATE_TICKET or not isinstance(reason, str):
            return needs_human("invalid_proposal")
        proposal = ProposedAction(action=CREATE_TICKET, args=args, reason=reason)
        return AgentResult(outcome="proposal", code="ok", model=model_name, proposal=proposal)
