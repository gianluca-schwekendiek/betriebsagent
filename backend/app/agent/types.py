"""Data types of the agent module (re-exported by app.agent.interface), free of Pydantic AI."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Protocol

ModelMode = Literal["disabled", "scripted", "bedrock"]

# What the agent is asked to do. Each task can use its own model (decision 0028).
AgentTask = Literal["support"]
AGENT_TASKS: tuple[AgentTask, ...] = ("support",)


class AgentConfigurationError(Exception):
    """The model settings are not allowed. Names settings, never secrets."""


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentStep:
    """One finished model or tool call, without content. Unknown values are None, never 0."""

    kind: Literal["model", "tool"]
    code: str
    duration_ms: int
    tool: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None


# Called right after every step, so steps and their costs are known even after a crash.
RecordStep = Callable[[AgentStep], Awaitable[None]]


@dataclass(frozen=True, slots=True, kw_only=True)
class ProposedAction:
    """A write action proposed by the model. Nothing has been written and nothing is checked."""

    action: str
    args: dict[str, Any]
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentAccess:
    """Rights of the person who asked. The code sets them, never the model.

    External readers (callers on the phone) see public knowledge only.
    """

    roles: tuple[str, ...] = ()
    areas: tuple[str, ...] = ()
    external: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceRef:
    """A knowledge chunk an answer cites. Found in this run and readable for the person."""

    label: str
    source: str
    external_id: str
    title: str
    heading: str


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentResult:
    """`answer` has a text, `proposal` an action; otherwise `code` says why a person takes over."""

    outcome: Literal["answer", "proposal", "needs_human"]
    code: str
    model: str
    text: str | None = None
    proposal: ProposedAction | None = None
    sources: tuple[SourceRef, ...] = ()


class ModelClient(Protocol):
    """The only access to models."""

    async def run(
        self, task: AgentTask, request: str, record: RecordStep, access: AgentAccess
    ) -> AgentResult:
        """Run the agent for a task with the task's model. It reads, but never writes.

        Knowledge search uses `access`, the rights of the person who asked.
        """
        ...
