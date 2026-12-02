"""Public interface of the agent module, the only module that calls models.

Other modules import from this module only via this file. It exposes no Pydantic AI types. The
agent reads through the connectors and proposes actions; it never writes to external systems.
"""

from app.agent.client import PydanticModelClient
from app.agent.embeddings import (
    BedrockEmbedder,
    EmbeddingError,
    EmbedKind,
    ScriptedEmbedder,
    check_embedding_settings,
    create_embedder,
)
from app.agent.local_embeddings import LOCAL_MODEL, LOCAL_REVISION, LocalEmbedder
from app.agent.types import (
    AGENT_TASKS,
    AgentAccess,
    AgentConfigurationError,
    AgentResult,
    AgentStep,
    AgentTask,
    ModelClient,
    ProposedAction,
    RecordStep,
    SourceRef,
)
from app.core.settings import Settings
from app.knowledge.interface import KnowledgeService


def create_model_client(
    settings: Settings,
    knowledge: KnowledgeService | None = None,
    embedder: ScriptedEmbedder | BedrockEmbedder | None = None,
) -> ModelClient:
    """Raises AgentConfigurationError if the model settings are not allowed.

    With `knowledge`, the agent can search the knowledge base with the rights of the person who
    asked; `embedder` adds the meaning of the query to the full-text search.
    """
    return PydanticModelClient(settings, knowledge=knowledge, embedder=embedder)


__all__ = [
    "AGENT_TASKS",
    "LOCAL_MODEL",
    "LOCAL_REVISION",
    "AgentAccess",
    "AgentConfigurationError",
    "AgentResult",
    "AgentStep",
    "AgentTask",
    "BedrockEmbedder",
    "EmbedKind",
    "EmbeddingError",
    "LocalEmbedder",
    "ModelClient",
    "ProposedAction",
    "RecordStep",
    "ScriptedEmbedder",
    "SourceRef",
    "check_embedding_settings",
    "create_embedder",
    "create_model_client",
]
