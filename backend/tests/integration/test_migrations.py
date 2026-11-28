from alembic import command

from app.core.settings import Settings
from tests.integration.helpers import alembic_config


def test_models_match_migrations_and_downgrade_works(migrated: Settings) -> None:
    cfg = alembic_config(migrated)
    command.check(cfg)  # raises when models and migrations differ
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    command.check(cfg)
