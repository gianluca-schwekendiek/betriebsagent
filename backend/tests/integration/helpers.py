"""Shared helpers for integration tests."""

from pathlib import Path

from alembic.config import Config

from app.core.db import database_url
from app.core.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://testserver"


def alembic_config(settings: Settings) -> Config:
    cfg = Config(toml_file=str(ROOT / "pyproject.toml"))
    cfg.attributes["sqlalchemy_url"] = database_url(settings)
    return cfg
