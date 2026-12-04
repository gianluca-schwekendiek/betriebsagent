"""Public interface of the agent module, the only module that calls models.

Other modules import from this module only via this file. It exposes no Pydantic AI types. The
agent reads through the connectors and proposes actions; it never writes to external systems.
"""

from collections.abc import Sequence

from app.agent.benchmark import (
    AnswerJudge,
    JudgeVerdict,
    benchmark_settings,
    estimate_usd,
    prompt_version,
    step_cost_usd,
)
from app.agent.client import PydanticModelClient, day_estimate
from app.agent.embeddings import (
    BedrockEmbedder,
    EmbeddingError,
    EmbedKind,
    ScriptedEmbedder,
    check_embedding_settings,
    create_embedder,
)
from app.agent.local_embeddings import LOCAL_MODEL, LOCAL_REVISION, LocalEmbedder
from app.agent.providers import SCRIPTED_MODEL_NAME, check_cost_limit
from app.agent.types import (
    AGENT_TASKS,
    AgentAccess,
    AgentConfigurationError,
    AgentResult,
    AgentStep,
    AgentTask,
    ChatTurn,
    DayCosts,
    ExtractedInvoice,
    ExtractedLine,
    ExtractionResult,
    ModelClient,
    ProposedAction,
    RecordStep,
    SourceRef,
    SpentToday,
)
from app.core.settings import Settings
from app.knowledge.interface import KnowledgeService


def create_model_client(
    settings: Settings,
    knowledge: KnowledgeService | None = None,
    embedder: ScriptedEmbedder | BedrockEmbedder | None = None,
    *,
    spent_today: SpentToday | None = None,
    assignees: Sequence[str] = (),
) -> ModelClient:
    """Raises AgentConfigurationError if the model settings are not allowed.

    With `knowledge`, the agent can search the knowledge base with the rights of the person who
    asked; `embedder` adds the meaning of the query to the full-text search. `spent_today`
    reads the costs for the daily limit, `assignees` are the names an assignment may use.
    """
    return PydanticModelClient(
        settings,
        knowledge=knowledge,
        embedder=embedder,
        spent_today=spent_today,
        assignees=assignees,
    )


__all__ = [
    "AGENT_TASKS",
    "LOCAL_MODEL",
    "LOCAL_REVISION",
    "SCRIPTED_MODEL_NAME",
    "AgentAccess",
    "AgentConfigurationError",
    "AgentResult",
    "AgentStep",
    "AgentTask",
    "AnswerJudge",
    "BedrockEmbedder",
    "ChatTurn",
    "DayCosts",
    "EmbedKind",
    "EmbeddingError",
    "ExtractedInvoice",
    "ExtractedLine",
    "ExtractionResult",
    "JudgeVerdict",
    "LocalEmbedder",
    "ModelClient",
    "ProposedAction",
    "RecordStep",
    "ScriptedEmbedder",
    "SourceRef",
    "SpentToday",
    "benchmark_settings",
    "check_cost_limit",
    "check_embedding_settings",
    "create_embedder",
    "create_model_client",
    "day_estimate",
    "estimate_usd",
    "prompt_version",
    "step_cost_usd",
]
