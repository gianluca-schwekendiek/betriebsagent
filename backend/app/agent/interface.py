"""Public interface of the agent module, the only module that calls models.

Other modules import from this module only via this file. It exposes no Pydantic AI types. The
agent reads through the connectors and proposes actions; it never writes to external systems.
"""

from app.agent.client import PydanticModelClient
from app.agent.types import (
    AGENT_TASKS,
    AgentConfigurationError,
    AgentResult,
    AgentStep,
    AgentTask,
    ModelClient,
    ProposedAction,
    RecordStep,
)
from app.core.settings import Settings


def create_model_client(settings: Settings) -> ModelClient:
    """Raises AgentConfigurationError if the model settings are not allowed."""
    return PydanticModelClient(settings)


__all__ = [
    "AGENT_TASKS",
    "AgentConfigurationError",
    "AgentResult",
    "AgentStep",
    "AgentTask",
    "ModelClient",
    "ProposedAction",
    "RecordStep",
    "create_model_client",
]
