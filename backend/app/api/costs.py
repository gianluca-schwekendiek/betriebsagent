"""Model costs of the day, read alike for the daily limit (decision 0032) and the dashboard."""

from typing import Final

from app.agent.interface import SCRIPTED_MODEL_NAME, DayCosts, ScriptedEmbedder
from app.audit.interface import AuditService

# The scripted models cost nothing and report no tokens.
FREE_MODELS: Final = (SCRIPTED_MODEL_NAME, ScriptedEmbedder().model)


async def day_costs(audit: AuditService) -> DayCosts:
    costs = await audit.model_costs_today(FREE_MODELS)
    return DayCosts(
        priced_usd=costs.priced_usd,
        unpriced_input_tokens=costs.unpriced_input_tokens,
        unpriced_output_tokens=costs.unpriced_output_tokens,
        unmeasured_calls=costs.unmeasured_calls,
    )
