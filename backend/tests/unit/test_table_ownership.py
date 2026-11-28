"""Every table belongs to exactly one module: its schema equals the module name."""

import importlib
from pathlib import Path

import pytest
from sqlalchemy import MetaData

from migrations.target_metadata import TARGET_METADATA

APP_DIR = Path(__file__).resolve().parents[2] / "app"
MODULES_WITH_TABLES = sorted(p.parent.name for p in APP_DIR.glob("*/models.py"))


@pytest.mark.parametrize("module", MODULES_WITH_TABLES)
def test_tables_live_in_module_schema(module: str) -> None:
    models = importlib.import_module(f"app.{module}.models")
    metadatas = [
        v.metadata
        for v in vars(models).values()
        if isinstance(getattr(v, "metadata", None), MetaData)
    ]
    tables = [t for m in metadatas for t in m.tables.values()]
    assert tables, f"app.{module}.models defines no tables"
    assert {t.schema for t in tables} == {module}


def test_alembic_knows_every_module_schema() -> None:
    assert {m.schema for m in TARGET_METADATA} == set(MODULES_WITH_TABLES)
