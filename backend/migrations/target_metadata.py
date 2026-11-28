"""Registry of all module metadata handled by Alembic (one schema per module)."""

from sqlalchemy import MetaData

from app.auth.models import AuthBase

TARGET_METADATA: list[MetaData] = [AuthBase.metadata]
MODULE_SCHEMAS: frozenset[str] = frozenset(m.schema for m in TARGET_METADATA if m.schema)
