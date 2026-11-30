"""Selects the model: none, a scripted test model or Claude on AWS Bedrock."""

import os
import re
from typing import Final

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
from pydantic_ai.providers.bedrock import BedrockProvider

from app.agent.types import AgentConfigurationError
from app.core.settings import SecretNotFoundError, Settings

SCRIPTED_MODEL_NAME: Final = "scripted"
BEDROCK_KEY_NAME: Final = "bedrock_api_key"

# From Frankfurt, the EU profiles of the Claude 5.5 models route only to regions in the EU. From
# Zurich or London they would also use regions outside the EU (docs/BEDROCK.md).
_ALLOWED_REGIONS: Final = frozenset({"eu-central-1"})
_EU_PROFILE_PREFIX: Final = "eu."

_TICKET_ID: Final = re.compile(r"\bT-\d+\b")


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


def _scripted_response(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Test data, not a real model: a question gets an answer, anything else a proposal."""
    text = _user_text(messages).strip()
    if text.endswith("?"):
        return ModelResponse(parts=[TextPart("Testmodell: Diese Antwort ist fest programmiert.")])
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


def scripted_model() -> Model:
    return FunctionModel(_scripted_response, model_name=SCRIPTED_MODEL_NAME)


def bedrock_model(settings: Settings) -> Model:
    """Read the API key for every run, so a new key works without a restart."""
    try:
        key = settings.read_bedrock_secret(BEDROCK_KEY_NAME).get_secret_value()
    except SecretNotFoundError:
        msg = "no Bedrock API key"
        raise AgentConfigurationError(msg) from None
    # Otherwise, botocore sends a request up to three times, for example after a timeout. The
    # limits and the history would only show one call. The provider has no option for this.
    os.environ["AWS_MAX_ATTEMPTS"] = "1"
    provider = BedrockProvider(
        api_key=key,
        region_name=settings.bedrock_region,
        aws_connect_timeout=settings.bedrock_connect_timeout_seconds,
        aws_read_timeout=settings.bedrock_read_timeout_seconds,
    )
    return BedrockConverseModel(settings.bedrock_model, provider=provider)


def check_model_settings(settings: Settings) -> None:
    """Refuse settings that could leave the EU or use test answers in production."""
    if settings.agent_model_mode == "scripted" and settings.app_env == "production":
        msg = "agent_model_mode=scripted is not allowed in production"
        raise AgentConfigurationError(msg)
    if settings.agent_model_mode == "bedrock":
        if settings.bedrock_region not in _ALLOWED_REGIONS:
            msg = "bedrock_region is not allowed"
            raise AgentConfigurationError(msg)
        if not settings.bedrock_model.startswith(_EU_PROFILE_PREFIX):
            msg = "bedrock_model must be an EU inference profile"
            raise AgentConfigurationError(msg)


def build_model(settings: Settings) -> Model:
    check_model_settings(settings)
    match settings.agent_model_mode:
        case "scripted":
            return scripted_model()
        case "bedrock":
            return bedrock_model(settings)
        case "disabled":
            msg = "no model is configured"
            raise AgentConfigurationError(msg)
