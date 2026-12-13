"""Limits of decision 0064 without a database: model runs at the same time and the values from
the .env."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agent.client import PydanticModelClient
from app.agent.interface import AgentAccess, AgentStep
from app.core.settings import Settings

pytestmark = pytest.mark.anyio


async def test_only_the_allowed_number_of_model_runs_work_at_once() -> None:
    active = peak = 0

    async def model(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.05)
        active -= 1
        return ModelResponse(parts=[TextPart("Antwort.")])

    @asynccontextmanager
    async def reader(_settings: Settings) -> AsyncIterator[Any]:
        yield object()

    async def record(_step: AgentStep) -> None:
        return None

    settings = Settings(app_env="test", agent_model_mode="scripted", agent_parallel_runs=2)
    client = PydanticModelClient(
        settings, lambda _s, _t: FunctionModel(model, model_name="m"), reader
    )
    results = await asyncio.gather(
        *(client.run("support", "Frage", record, AgentAccess()) for _ in range(5))
    )
    assert [r.outcome for r in results] == ["answer"] * 5
    assert peak == 2


def test_the_limits_come_from_the_env_and_empty_switches_them_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    defaults = Settings(app_env="test")
    assert (
        defaults.agent_requests_per_person_day,
        defaults.agent_requests_per_sender_day,
        defaults.phone_calls_per_number_day,
        defaults.invoice_uploads_per_person_day,
        defaults.article_versions_per_person_day,
        defaults.agent_parallel_runs,
    ) == (100, 10, 5, 100, 500, 4)
    monkeypatch.setenv("AGENT_REQUESTS_PER_PERSON_DAY", "")
    monkeypatch.setenv("PHONE_CALLS_PER_NUMBER_DAY", "3")
    changed = Settings(app_env="test")
    assert (changed.agent_requests_per_person_day, changed.phone_calls_per_number_day) == (None, 3)
    monkeypatch.setenv("AGENT_REQUESTS_PER_SENDER_DAY", "0")
    with pytest.raises(ValidationError):
        Settings(app_env="test")
