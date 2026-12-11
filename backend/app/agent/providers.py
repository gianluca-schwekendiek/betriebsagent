"""Selects the model: none, a scripted test model, or a real model on AWS Bedrock or Google Vertex
AI (decision 0062)."""

import os
import re
from typing import Any, Final

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import Model
from pydantic_ai.models.bedrock import BedrockConverseModel
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agent.aws import bedrock_provider
from app.agent.google import is_vertex_model, vertex_model, vertex_stays_in_the_eu
from app.agent.invoice import scripted_invoice
from app.agent.types import (
    AGENT_TASKS,
    AgentConfigurationError,
    AgentTask,
    ModelNotSelectableError,
)
from app.core.settings import Settings

SCRIPTED_MODEL_NAME: Final = "scripted"

# From Frankfurt, the EU profiles of the Claude 5.5 models route only to regions in the EU. From
# Zurich or London they would also use regions outside the EU (docs/BEDROCK.md).
_ALLOWED_REGIONS: Final = frozenset({"eu-central-1"})
_EU_PROFILE_PREFIX: Final = "eu."
# A model ID without a geographic prefix runs in the region of the call, which is Frankfurt. On
# Bedrock, OpenAI has no EU profile; its models in Frankfurt may be used directly (decision 0052).
IN_REGION_PROVIDERS: Final = frozenset({"openai"})
# Tested on Bedrock (docs/STATUS.md). Later, only a benchmark run adds a model (docs/PLAN.md).
DEFAULT_ALLOWED_MODELS: Final = frozenset(
    {"eu.anthropic.claude-haiku-5-5", "eu.anthropic.claude-haiku-4-5-20251001-v1:0"}
)

_TICKET_ID: Final = re.compile(r"\bT-\d+\b")
# Triage also knows Jira numbers; the code checks them against the configured system.
_ANY_TICKET_ID: Final = re.compile(r"\b(?:T-\d+|SCRUM-\d+)\b")
_ASSIGNEE: Final = re.compile(r"\ban\s+([A-Za-zÄÖÜäöüß0-9][A-Za-zÄÖÜäöüß0-9._-]*)")
_SCRIPTED_REASON: Final = "Testmodell: Dieser Vorschlag ist fest programmiert."


def _user_text(messages: list[ModelMessage]) -> str:
    for message in messages:
        if isinstance(message, ModelRequest):
            for part in message.parts:
                if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                    return part.content
    return ""


def _has_tool_result(messages: list[ModelMessage]) -> bool:
    return any(
        isinstance(part, ToolReturnPart)
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
    )


def _knowledge_found(messages: list[ModelMessage]) -> bool | None:
    """None before the knowledge search, then whether it found anything."""
    for message in messages:
        if isinstance(message, ModelRequest):
            for part in message.parts:
                if isinstance(part, ToolReturnPart) and part.tool_name == "search_knowledge":
                    content = part.content
                    return isinstance(content, dict) and bool(content.get("items"))
    return None


def _scripted_response(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Test data, not a real model: a question gets an answer from the knowledge base, anything
    else a proposal."""
    text = _user_text(messages).strip()
    if text.endswith("?"):
        found = _knowledge_found(messages)
        if found is None:
            return ModelResponse(parts=[ToolCallPart("search_knowledge", {"query": text})])
        answer = (
            "Testmodell: Diese Antwort ist fest programmiert. Quelle: [Q1]"
            if found
            else "Testmodell: Dazu habe ich keine Quelle gefunden."
        )
        return ModelResponse(parts=[TextPart(answer)])
    ticket = _TICKET_ID.search(text)
    if ticket is not None and not _has_tool_result(messages):
        return ModelResponse(parts=[ToolCallPart("get_ticket", {"ticket_id": ticket.group()})])
    proposal = {
        "subject": (text.splitlines() or [""])[0][:200] or "Ohne Betreff",
        "description": text[:20_000],
        "category": "general",
        "urgency": "normal",
        "contact_id": None,
        "reason": "Testmodell: Dieser Vorschlag ist fest programmiert.",
    }
    return ModelResponse(parts=[ToolCallPart("create_ticket", proposal)])


_ASK_TICKET: Final = "Testmodell: Um welche Ticketnummer geht es?"
_ASK_ASSIGNEE: Final = "Testmodell: Wem soll ich das Ticket zuweisen?"
_QUESTIONS_BACK: Final = frozenset({_ASK_TICKET, _ASK_ASSIGNEE})


def _turns_of(messages: list[ModelMessage]) -> list[tuple[str, str]]:
    """User messages and text answers in order; tool calls and their results left out."""
    turns: list[tuple[str, str]] = []
    for message in messages:
        for part in message.parts:
            if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                turns.append(("user", part.content.strip()))
            elif isinstance(part, TextPart):
                turns.append(("agent", part.content.strip()))
    return turns


def _open_request(messages: list[ModelMessage]) -> list[str]:
    """The user messages of the open request, the earlier ones first: the current message and
    those the test model only answered with a question back. Finished requests do not count."""
    texts: list[str] = []
    for role, text in reversed(_turns_of(messages)):
        if role == "user":
            texts.insert(0, text)
        elif text not in _QUESTIONS_BACK:
            break
    return texts or [""]


def _call(tool: str, args: dict[str, Any]) -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart(tool, args)])


def _text(text: str) -> ModelResponse:
    return ModelResponse(parts=[TextPart(text)])


_COMMENT: Final = re.compile(r"\bkommentar|\bkommentiere")
_ASSIGN: Final = re.compile(r"\bzuweis|\bweise\b")
_STATUS: Final = re.compile(r"\bstatus\b|\berledigt|\bschlie(?:ß|ss)|\bbearbeitung")


def _intent(words: str) -> str:
    if _COMMENT.search(words):
        return "comment_ticket"
    if _ASSIGN.search(words):
        return "assign_ticket"
    if _STATUS.search(words):
        return "set_ticket_status"
    return "create_ticket"


def _status(words: str) -> str:
    if "bearbeitung" in words:
        return "in_progress"
    if "öffne" in words or "offen" in words:
        return "open"
    return "closed"


def _triage_answer(messages: list[ModelMessage], text: str) -> ModelResponse:
    found = _knowledge_found(messages)
    if found is None:
        return _call("search_knowledge", {"query": text})
    if found:
        return _text("Testmodell: Diese Antwort ist fest programmiert. Quelle: [Q1]")
    return _call("hand_over", {"reason": "Testmodell: Dazu gibt es keine belastbare Quelle."})


def _create_proposal(current: str) -> ModelResponse:
    return _call(
        "create_ticket",
        {
            "subject": (current.splitlines() or [""])[0][:200] or "Ohne Betreff",
            "description": current[:20_000],
            "category": "general",
            "urgency": "normal",
            "contact_id": None,
            "reason": _SCRIPTED_REASON,
        },
    )


def _ticket_proposal(action: str, ticket: str, texts: list[str]) -> ModelResponse:
    words = " ".join(texts).lower()
    if action == "comment_ticket":
        said = (t for t in reversed(texts) if ":" in t and _COMMENT.search(t.lower()))
        source = next(said, texts[-1])
        comment = source.partition(":")[2].strip() or source
        return _call(
            "comment_ticket", {"ticket_id": ticket, "text": comment, "reason": _SCRIPTED_REASON}
        )
    if action == "set_ticket_status":
        args = {"ticket_id": ticket, "status": _status(words), "reason": _SCRIPTED_REASON}
        return _call("set_ticket_status", args)
    names = [found for text in texts for found in _ASSIGNEE.findall(text)]
    if not names:
        return _text(_ASK_ASSIGNEE)
    args = {"ticket_id": ticket, "assignee_name": names[-1], "reason": _SCRIPTED_REASON}
    return _call("assign_ticket", args)


def _triage_change(messages: list[ModelMessage], texts: list[str]) -> ModelResponse:
    action = _intent(" ".join(texts).lower())
    if action == "create_ticket":
        return _create_proposal(texts[-1])
    tickets = [found for text in texts for found in _ANY_TICKET_ID.findall(text)]
    if not tickets:
        return _text(_ASK_TICKET)
    if not _has_tool_result(messages):
        return _call("get_ticket", {"ticket_id": tickets[-1]})
    return _ticket_proposal(action, tickets[-1], texts)


def _scripted_triage(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Test data, not a real model. Reads the conversation like a real model would: the current
    message decides between question and change; the messages before it complete missing values
    only while they belong to the open request, so a finished request never decides the next."""
    texts = _open_request(messages)
    current = texts[-1]
    if "mensch" in current.lower():
        return _call("hand_over", {"reason": "Testmodell: Ein Mensch wurde gewünscht."})
    if current.endswith("?"):
        return _triage_answer(messages, current)
    return _triage_change(messages, texts)


_HUMAN: Final = re.compile(r"\b(?:mensch|mitarbeiter|mitarbeiterin|person)\b")


def _scripted_phone(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Test data, not a real model. The caller's current sentence decides: a person is wanted,
    a question gets an answer from public knowledge, anything else becomes a ticket proposal."""
    current = _open_request(messages)[-1]
    if _HUMAN.search(current.lower()):
        return _call("hand_over", {"reason": "Testmodell: Der Anrufer möchte einen Menschen."})
    if current.endswith("?"):
        return _triage_answer(messages, current)
    return _call(
        "create_ticket",
        {
            "subject": (current.splitlines() or [""])[0][:200] or "Ohne Betreff",
            "description": current[:20_000],
            "category": "general",
            "urgency": "normal",
            "reason": _SCRIPTED_REASON,
        },
    )


_MAIL_FIELD: Final = re.compile(r"^(Nachricht|Von|Betreff): (.*)$", re.MULTILINE)


def _scripted_mail(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Test data, not a real model. A mail whose text asks something gets an answer to its
    sender proposed; any other mail none (decision 0060)."""
    request = _user_text(messages)
    if request.startswith("Auftrag:"):
        return _scripted_new_mail(request)
    fields = dict(_MAIL_FIELD.findall(request))
    text = request.partition("\nText:\n")[2]
    if "?" not in text or "Von" not in fields or "Nachricht" not in fields:
        return _text("Testmodell: Diese Mail braucht keine Antwort.")
    return _call(
        "send_mail",
        {
            "recipients": [fields["Von"]],
            "cc": [],
            "subject": f"Re: {fields.get('Betreff', '')}"[:300],
            "text": "Testmodell: Vielen Dank für Ihre Nachricht. Wir melden uns in Kürze.",
            "in_reply_to": fields["Nachricht"],
            "reason": _SCRIPTED_REASON,
        },
    )


_ORDER_TO: Final = re.compile(r"^An: (.*)$", re.MULTILINE)


def _scripted_new_mail(request: str) -> ModelResponse:
    """A person asked for a new mail (decision 0060): to the addresses of the line `An:`."""
    found = _ORDER_TO.search(request)
    recipients = [item for item in (found[1] if found else "").split(", ") if item]
    if not recipients:
        return _text("Testmodell: Für die neue Mail fehlen Empfänger.")
    wish = request.partition("\nAnliegen:\n")[2].strip() or "(ohne Anliegen)"
    return _call(
        "send_mail",
        {
            "recipients": recipients,
            "cc": [],
            "subject": f"Testmodell: {(wish.splitlines() or [''])[0]}"[:300],
            "text": f"Testmodell: {wish}"[:20_000],
            "in_reply_to": None,
            "reason": _SCRIPTED_REASON,
        },
    )


def scripted_model(task: AgentTask = "support") -> Model:
    match task:
        case "triage":
            return FunctionModel(_scripted_triage, model_name=SCRIPTED_MODEL_NAME)
        case "invoice":
            return FunctionModel(scripted_invoice, model_name=SCRIPTED_MODEL_NAME)
        case "support":
            return FunctionModel(_scripted_response, model_name=SCRIPTED_MODEL_NAME)
        case "phone":
            return FunctionModel(_scripted_phone, model_name=SCRIPTED_MODEL_NAME)
        case "mail":
            return FunctionModel(_scripted_mail, model_name=SCRIPTED_MODEL_NAME)


def model_id_for(settings: Settings, task: AgentTask) -> str:
    """The model of a task: its own entry, otherwise agent_model."""
    match task:
        case "support":
            return settings.agent_model_support or settings.agent_model
        case "triage":
            return settings.agent_model_triage or settings.agent_model
        case "invoice":
            return settings.agent_model_invoice or settings.agent_model
        case "phone":
            return settings.agent_model_phone or settings.agent_model
        case "mail":
            return settings.agent_model_mail or settings.agent_model


def allowed_models(settings: Settings) -> frozenset[str]:
    entries = {entry.strip() for entry in settings.agent_allowed_models.split(",")}
    return frozenset(entries - {""}) or DEFAULT_ALLOWED_MODELS


# Names for the choice in the chat (decision 0054); a model without a name shows its ID.
_MODEL_LABELS: Final[dict[str, str]] = {
    SCRIPTED_MODEL_NAME: "Testmodell",
    "none": "Kein Modell",
    "eu.anthropic.claude-haiku-5-5": "Claude Haiku 5.5",
    "eu.anthropic.claude-sonnet-5-5": "Claude Sonnet 5.5",
    "eu.anthropic.claude-opus-5-5": "Claude Opus 5.5",
    "eu.anthropic.claude-haiku-4-5-20251001-v1:0": "Claude Haiku 4.5",
    "eu.amazon.nova-2-lite-v1:0": "Nova 2 Lite",
    "eu.amazon.nova-pro-v1:0": "Nova Pro",
    "openai.gpt-oss-120b-1:0": "gpt-oss-120b",
    "openai.gpt-oss-20b-1:0": "gpt-oss-20b",
    "vertex:eu:claude-opus-5-5": "Claude Opus 5.5 (Vertex)",
    "vertex:eu:claude-sonnet-5-5": "Claude Sonnet 5.5 (Vertex)",
    "vertex:eu:claude-haiku-5-5": "Claude Haiku 5.5 (Vertex)",
    "vertex:eu:claude-sonnet-5": "Claude Sonnet 5 (Vertex)",
}


def model_label(model_id: str) -> str:
    return _MODEL_LABELS.get(model_id, model_id)


def model_name(settings: Settings, task: AgentTask) -> str:
    """The name of the model a run of this task uses, as recorded with the case."""
    match settings.agent_model_mode:
        case "live":
            return model_id_for(settings, task)
        case "scripted":
            return SCRIPTED_MODEL_NAME
        case "disabled":
            return "none"


def selectable_models(settings: Settings) -> tuple[str, ...]:
    """The models a person may choose for a chat or a test request (decision 0054): those in
    agent_allowed_models that stay in the EU. Without real models there is no choice."""
    if settings.agent_model_mode != "live":
        return ()
    return tuple(sorted(m for m in allowed_models(settings) if stays_in_the_eu(m)))


def check_selectable(settings: Settings, model: str | None) -> str | None:
    """The chosen model, checked when the request arrives; None stands for the task's model.
    Raises ModelNotSelectableError."""
    if model is not None and model not in selectable_models(settings):
        raise ModelNotSelectableError
    return model


def with_chosen_model(settings: Settings, task: AgentTask, chosen: str | None) -> Settings:
    """The settings for one run: the chosen model if it may still be chosen, otherwise the
    task's model, for example after the allowed list changed (decision 0054)."""
    if chosen is None or chosen not in selectable_models(settings):
        return settings
    return settings.model_copy(update={f"agent_model_{task}": chosen})


def live_model(settings: Settings, model_id: str) -> Model:
    """A real model: Claude on Vertex AI for a vertex: ID, otherwise a model on Bedrock."""
    if is_vertex_model(model_id):
        return vertex_model(settings, model_id)
    return bedrock_model(settings, model_id)


def bedrock_model(settings: Settings, model_id: str) -> Model:
    """A new provider for every run: a new API key works without a restart (app/agent/aws.py)."""
    # Otherwise, botocore sends a request up to three times, for example after a timeout. The
    # limits and the history would only show one call. The provider has no option for this.
    os.environ["AWS_MAX_ATTEMPTS"] = "1"
    return BedrockConverseModel(model_id, provider=bedrock_provider(settings))


def stays_in_the_eu(model_id: str) -> bool:
    """On Bedrock an EU inference profile, or a model of a provider in IN_REGION_PROVIDERS, called
    directly in the region of the call (decision 0052); on Vertex AI the location eu (0062)."""
    if is_vertex_model(model_id):
        return vertex_stays_in_the_eu(model_id)
    provider, dot, name = model_id.partition(".")
    return model_id.startswith(_EU_PROFILE_PREFIX) or (
        provider in IN_REGION_PROVIDERS and dot == "." and name != ""
    )


def check_region(settings: Settings) -> None:
    if settings.bedrock_region not in _ALLOWED_REGIONS:
        msg = "bedrock_region is not allowed"
        raise AgentConfigurationError(msg)


def check_model_settings(settings: Settings) -> None:
    """Refuse settings that could leave the EU, use an untested model or test answers in
    production. Names settings, never values."""
    if settings.agent_model_mode == "scripted" and settings.app_env == "production":
        msg = "agent_model_mode=scripted is not allowed in production"
        raise AgentConfigurationError(msg)
    if settings.agent_model_mode == "live":
        check_region(settings)
        allowed = allowed_models(settings)
        if not all(stays_in_the_eu(model) for model in allowed):
            msg = "agent_allowed_models may only contain models that stay in the EU"
            raise AgentConfigurationError(msg)
        if any(is_vertex_model(model) for model in allowed) and not settings.vertex_project:
            msg = "vertex_project must be set when a Vertex model is allowed"
            raise AgentConfigurationError(msg)
        for task in AGENT_TASKS:
            model = model_id_for(settings, task)
            # Checked on its own as well, so the EU rule never depends on the list alone.
            if not stays_in_the_eu(model):
                msg = f"the model of task {task} must stay in the EU"
                raise AgentConfigurationError(msg)
            if model not in allowed:
                msg = f"the model of task {task} must be in agent_allowed_models"
                raise AgentConfigurationError(msg)


def check_cost_limit(settings: Settings) -> None:
    """In live mode the API needs a daily cost limit; it does not start without one."""
    if settings.agent_model_mode != "live":
        return
    limit = settings.agent_daily_cost_limit_usd
    if limit is None or limit <= 0:
        msg = "agent_daily_cost_limit_usd must be set to an amount above 0 in live mode"
        raise AgentConfigurationError(msg)
    if (
        settings.agent_fallback_input_usd_per_mtok <= 0
        or settings.agent_fallback_output_usd_per_mtok <= 0
    ):
        msg = "the fallback prices per million tokens must be above 0"
        raise AgentConfigurationError(msg)


def build_model(settings: Settings, task: AgentTask) -> Model:
    check_model_settings(settings)
    match settings.agent_model_mode:
        case "scripted":
            return scripted_model(task)
        case "live":
            return live_model(settings, model_id_for(settings, task))
        case "disabled":
            msg = "no model is configured"
            raise AgentConfigurationError(msg)
