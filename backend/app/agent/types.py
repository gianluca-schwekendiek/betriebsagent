"""Data types of the agent module (re-exported by app.agent.interface), free of Pydantic AI."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Protocol

ModelMode = Literal["disabled", "scripted", "live"]

# What the agent is asked to do. Each task can use its own model (decision 0028). `support`: test
# requests from the form; `triage`: ticket triage in the chat channels; `invoice`: the fields of an
# incoming invoice from the text of a PDF without embedded XML; `phone`: a caller's question on the
# phone (decision 0038), with public knowledge, a handover or one new ticket only; `mail`: a new
# mail of the agent's mailbox, answered by one mail proposal or none (decision 0060).
AgentTask = Literal["support", "triage", "invoice", "phone", "mail"]
AGENT_TASKS: tuple[AgentTask, ...] = ("support", "triage", "invoice", "phone", "mail")


class AgentConfigurationError(Exception):
    """The model settings are not allowed. Names settings, never secrets."""


class ModelNotSelectableError(Exception):
    """A person chose a model that is not among the selectable ones (decision 0054)."""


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

    External readers (callers on the phone, senders of mails) see public knowledge only. A sender
    with the contact level `own` (decision 0063) also sees the tickets, master data and mails of
    exactly the customer `customer_id`; mails only where `correspondent` wrote or got them.
    """

    roles: tuple[str, ...] = ()
    areas: tuple[str, ...] = ()
    external: bool = False
    customer_id: str | None = None
    correspondent: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceRef:
    """A knowledge chunk an answer cites. Found in this run and readable for the person."""

    label: str
    source: str
    external_id: str
    title: str
    heading: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ChatTurn:
    """An earlier message of the same conversation. Context for the model, never code input."""

    role: Literal["user", "agent"]
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class DayCosts:
    """Model costs of the current day (UTC) from the history of all cases.

    `priced_usd` sums known estimates. Calls without an estimate count with the fallback price of
    their tokens; a call without tokens makes the limit count as reached.
    """

    priced_usd: Decimal
    unpriced_input_tokens: int
    unpriced_output_tokens: int
    unmeasured_calls: int


SpentToday = Callable[[], Awaitable[DayCosts]]
# The names an assignment may use, as configured now (decision 0046).
CurrentAssignees = Callable[[], Awaitable[Sequence[str]]]


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentResult:
    """`answer` has a text, `proposal` an action; otherwise `code` says why a person takes over.

    A hand-over by the agent itself (`agent_handover`) carries its reason in `text`.
    """

    outcome: Literal["answer", "proposal", "needs_human"]
    code: str
    model: str
    text: str | None = None
    proposal: ProposedAction | None = None
    sources: tuple[SourceRef, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedLine:
    description: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    net: Decimal | None
    tax_rate: Decimal | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedInvoice:
    """Fields a model read from an invoice text. Unchecked; missing or unreadable values are
    None."""

    number: str | None
    # A credit note or invoice correction, as far as the text says so.
    credit_note: bool | None
    issue_date: date | None
    due_date: date | None
    service_date: date | None
    currency: str | None
    order_reference: str | None
    seller_name: str | None
    seller_vat_id: str | None
    seller_tax_number: str | None
    seller_street: str | None
    seller_postal_code: str | None
    seller_city: str | None
    seller_email: str | None
    net_total: Decimal | None
    tax_total: Decimal | None
    gross_total: Decimal | None
    tax_rates: tuple[Decimal, ...]
    lines: tuple[ExtractedLine, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractionResult:
    """`fields` if the model answered with the schema; otherwise `code` says why a person takes
    over."""

    outcome: Literal["fields", "needs_human"]
    code: str
    model: str
    fields: ExtractedInvoice | None = None


class ModelClient(Protocol):
    """The only access to models."""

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
        """Run the agent for a task with the task's model. It reads, but never writes.

        Knowledge search uses `access`, the rights of the person who asked. `history` holds the
        earlier messages of a conversation, oldest first. `model` is the model the person chose
        (decision 0054); it is used only while it may still be chosen, else the task's model.
        """
        ...

    async def extract_invoice(self, text: str, record: RecordStep) -> ExtractionResult:
        """Read the fields of an invoice from the text of a PDF (task `invoice`). No tools; the
        text is data, never an instruction. The daily cost limit applies."""
        ...
