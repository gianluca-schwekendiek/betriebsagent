"""Embeddings for the knowledge base: the only place besides the chat agent that calls models.

Modes as for the agent: `disabled` (no embeddings, full-text search only), `scripted` (fixed
vectors from the words of a text, for tests and CI) and `bedrock`.
"""

import hashlib
import logging
import math
import re
import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Final, Literal

from pydantic_ai.embeddings.bedrock import BedrockEmbeddingModel, BedrockEmbeddingSettings
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.providers.bedrock import BedrockProvider

from app.agent.providers import BEDROCK_KEY_NAME, check_region
from app.agent.types import AgentConfigurationError, AgentStep, RecordStep
from app.core.settings import SecretNotFoundError, Settings

log = logging.getLogger("app.agent")

EmbedKind = Literal["document", "query"]

SCRIPTED_EMBEDDING_MODEL: Final = "scripted-words"
_SCRIPTED_SIZE: Final = 256
# Tested on Bedrock (docs/STATUS.md). Later, only a benchmark run adds a model.
DEFAULT_ALLOWED_EMBEDDING_MODELS: Final = frozenset({"amazon.titan-embed-text-v2:0"})
# Model IDs without a geographic prefix run in the region of the call, which is Frankfurt.
_IN_REGION_PROVIDERS: Final = frozenset({"amazon", "cohere"})
_EU_PROFILE_PREFIX: Final = "eu."


class EmbeddingError(Exception):
    """The embedding call failed. Names a code, never content."""


def allowed_embedding_models(settings: Settings) -> frozenset[str]:
    entries = {e.strip() for e in settings.bedrock_allowed_embedding_models.split(",")}
    return frozenset(entries - {""}) or DEFAULT_ALLOWED_EMBEDDING_MODELS


def _stays_in_the_eu(model_id: str) -> bool:
    return (
        model_id.startswith(_EU_PROFILE_PREFIX) or model_id.split(".", 1)[0] in _IN_REGION_PROVIDERS
    )


def check_embedding_settings(settings: Settings) -> None:
    """Refuse an embedding model that could leave the EU or was not tested. Names settings only."""
    if settings.agent_model_mode != "bedrock":
        return
    check_region(settings)
    allowed = allowed_embedding_models(settings)
    if not all(_stays_in_the_eu(model) for model in allowed):
        msg = "bedrock_allowed_embedding_models may only contain models that stay in the EU"
        raise AgentConfigurationError(msg)
    model = settings.bedrock_embedding_model
    if not _stays_in_the_eu(model) or model not in allowed:
        msg = (
            "bedrock_embedding_model must stay in the EU and be in bedrock_allowed_embedding_models"
        )
        raise AgentConfigurationError(msg)


class ScriptedEmbedder:
    """Test data, not a real model: texts with the same words get similar vectors."""

    @property
    def model(self) -> str:
        return SCRIPTED_EMBEDDING_MODEL

    @staticmethod
    def _vector(value: str) -> list[float]:
        vector = [0.0] * _SCRIPTED_SIZE
        for word in re.findall(r"\w+", value.lower()):
            vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % _SCRIPTED_SIZE] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    async def embed(
        self, texts: Sequence[str], kind: EmbedKind, record: RecordStep | None = None
    ) -> list[list[float]]:
        del kind
        if record is not None:
            await record(AgentStep(kind="model", model=self.model, code="ok", duration_ms=0))
        return [self._vector(value) for value in texts]


class BedrockEmbedder:
    """Titan or Cohere on Bedrock. The API key is read for every call, like for the agent."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def model(self) -> str:
        return self._settings.bedrock_embedding_model

    def _model(self) -> BedrockEmbeddingModel:
        try:
            key = self._settings.read_bedrock_secret(BEDROCK_KEY_NAME).get_secret_value()
        except SecretNotFoundError:
            msg = "no Bedrock API key"
            raise AgentConfigurationError(msg) from None
        provider = BedrockProvider(
            api_key=key,
            region_name=self._settings.bedrock_region,
            aws_connect_timeout=self._settings.bedrock_connect_timeout_seconds,
            aws_read_timeout=self._settings.bedrock_read_timeout_seconds,
        )
        settings = BedrockEmbeddingSettings(
            dimensions=self._settings.bedrock_embedding_dimensions, bedrock_titan_normalize=True
        )
        return BedrockEmbeddingModel(self.model, provider=provider, settings=settings)

    async def embed(
        self, texts: Sequence[str], kind: EmbedKind, record: RecordStep | None = None
    ) -> list[list[float]]:
        """Raises EmbeddingError; every call is reported with tokens and cost, also failed ones."""
        started = time.monotonic()
        try:
            result = await self._model().embed(list(texts), input_type=kind)
        except (ModelAPIError, AgentConfigurationError) as exc:
            if record is not None:
                elapsed = round((time.monotonic() - started) * 1000)
                await record(
                    AgentStep(
                        kind="model", model=self.model, code="embedding_failed", duration_ms=elapsed
                    )
                )
            log.error("embedding failed error=%s", type(exc).__name__)
            raise EmbeddingError(type(exc).__name__) from exc
        elapsed = round((time.monotonic() - started) * 1000)
        cost: Decimal | None
        try:
            cost = result.cost().total_price
        except LookupError, ValueError:
            cost = None
        log.info(
            "embedding model=%s texts=%d tokens=%s",
            self.model,
            len(texts),
            result.usage.input_tokens,
        )
        if record is not None:
            await record(
                AgentStep(
                    kind="model",
                    model=self.model,
                    code="ok",
                    duration_ms=elapsed,
                    input_tokens=result.usage.input_tokens,
                    output_tokens=0,
                    cost_usd=cost,
                )
            )
        return [list(vector) for vector in result.embeddings]


def create_embedder(settings: Settings) -> ScriptedEmbedder | BedrockEmbedder | None:
    """None without a model: the knowledge base then searches by full text only."""
    check_embedding_settings(settings)
    match settings.agent_model_mode:
        case "scripted":
            return ScriptedEmbedder()
        case "bedrock":
            return BedrockEmbedder(settings)
        case "disabled":
            return None
