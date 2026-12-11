"""Tables of the dashboard module. All of them live in the Postgres schema "dashboard"."""

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import module_metadata

SCHEMA = "dashboard"


class DashboardBase(DeclarativeBase):
    metadata = module_metadata(SCHEMA)


class UserLayout(DashboardBase):
    """The start page a person arranged; without a row, the default of the role applies.

    Personal data: part of the export and the erasure per person (decision 0051).
    """

    __tablename__ = "user_layouts"

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    # [{"id": ..., "x": ..., "y": ..., "w": ..., "h": ...}], checked by the service.
    tiles: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UserPreference(DashboardBase):
    """Choices of a person for the start page, apart from the layout (11.12.2026): the currency of
    the model costs. Without a row, US dollars apply.

    Personal data: part of the export and the erasure per person.
    """

    __tablename__ = "user_preferences"
    __table_args__ = (CheckConstraint("currency IN ('USD', 'EUR')", name="currency"),)

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    currency: Mapped[str] = mapped_column(String(3))
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RoleDefault(DashboardBase):
    """What management set for a role: the start layout and the tiles the role may add."""

    __tablename__ = "role_defaults"

    role: Mapped[str] = mapped_column(String(32), primary_key=True)
    tiles: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    allowed: Mapped[list[str]] = mapped_column(JSONB)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
