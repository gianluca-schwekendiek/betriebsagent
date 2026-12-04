"""Shared helpers for integration tests."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Final

import pytest
from alembic.config import Config

from app.auth.interface import AuthService
from app.core.db import owner_database_url
from app.core.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://testserver"
_POLL_SECONDS: Final = 0.05


async def wait_until(condition: Callable[[], Awaitable[bool]], seconds: float = 20.0) -> None:
    """Wait for a state that cannot signal its changes, for example in the database."""
    for _ in range(round(seconds / _POLL_SECONDS)):
        if await condition():
            return
        await asyncio.sleep(_POLL_SECONDS)
    pytest.fail(f"condition not met within {seconds} seconds")


async def setup_code(service: AuthService, email: str) -> str:
    """The one-time code that setting up the second factor needs (milestone 9)."""
    issued = await service.issue_setup_code(email)
    assert issued is not None
    return issued.code


def alembic_config(settings: Settings) -> Config:
    """Migrations run as the owner of the schemas, as in the migrate service."""
    cfg = Config(toml_file=str(ROOT / "pyproject.toml"))
    cfg.attributes["sqlalchemy_url"] = owner_database_url(settings)
    return cfg
