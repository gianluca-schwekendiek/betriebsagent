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
from app.agent.client import KnowledgeSearch, PydanticModelClient, day_estimate
from app.agent.embeddings import (
    BedrockEmbedder,
    EmbeddingError,
    EmbedKind,
    ScriptedEmbedder,
    check_embedding_settings,
    create_embedder,
)
from app.agent.google import VERTEX_LOCATION
from app.agent.local_embeddings import LOCAL_MODEL, LOCAL_REVISION, LocalEmbedder
from app.agent.mail import mail_request
from app.agent.providers import (
    SCRIPTED_MODEL_NAME,
    check_cost_limit,
    check_selectable,
    model_id_for,
    model_label,
    model_name,
    selectable_models,
)
from app.agent.types import (
    AGENT_TASKS,
    AgentAccess,
    AgentConfigurationError,
    AgentResult,
    AgentStep,
    AgentTask,
    ChatTurn,
    CurrentAssignees,
    DayCosts,
    ExtractedInvoice,
    ExtractedLine,
    ExtractionResult,
    ModelClient,
    ModelNotSelectableError,
    ProposedAction,
    RecordStep,
    SourceRef,
    SpentToday,
)
from app.core.settings import CurrentSettings, Settings


def create_model_client(
    settings: Settings,
    knowledge: KnowledgeSearch | None = None,
    embedder: ScriptedEmbedder | BedrockEmbedder | None = None,
    *,
    spent_today: SpentToday | None = None,
    assignees: Sequence[str] = (),
    current: CurrentSettings | None = None,
    current_assignees: CurrentAssignees | None = None,
) -> ModelClient:
    """Raises AgentConfigurationError if the model settings are not allowed.

    With `knowledge`, the agent can search the knowledge base with the rights of the person who
    asked; `embedder` adds the meaning of the query to the full-text search. `spent_today`
    reads the costs for the daily limit, `assignees` are the names an assignment may use.
    `current` and `current_assignees` give the values an admin changed (decision 0046).
    """
    return PydanticModelClient(
        settings,
        knowledge=knowledge,
        embedder=embedder,
        spent_today=spent_today,
        assignees=assignees,
        current=current,
        current_assignees=current_assignees,
    )


__all__ = [
    "AGENT_TASKS",
    "LOCAL_MODEL",
    "LOCAL_REVISION",
    "SCRIPTED_MODEL_NAME",
    "VERTEX_LOCATION",
    "AgentAccess",
    "AgentConfigurationError",
    "AgentResult",
    "AgentStep",
    "AgentTask",
    "AnswerJudge",
    "BedrockEmbedder",
    "ChatTurn",
    "CurrentAssignees",
    "DayCosts",
    "EmbedKind",
    "EmbeddingError",
    "ExtractedInvoice",
    "ExtractedLine",
    "ExtractionResult",
    "JudgeVerdict",
    "KnowledgeSearch",
    "LocalEmbedder",
    "ModelClient",
    "ModelNotSelectableError",
    "ProposedAction",
    "RecordStep",
    "ScriptedEmbedder",
    "SourceRef",
    "SpentToday",
    "benchmark_settings",
    "check_cost_limit",
    "check_embedding_settings",
    "check_selectable",
    "create_embedder",
    "create_model_client",
    "day_estimate",
    "estimate_usd",
    "mail_request",
    "model_id_for",
    "model_label",
    "model_name",
    "prompt_version",
    "selectable_models",
    "step_cost_usd",
]
