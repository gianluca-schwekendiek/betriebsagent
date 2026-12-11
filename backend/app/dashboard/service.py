"""Start pages: the layout of each person and the defaults management sets per role (0051)."""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.core.db import Database
from app.dashboard.models import RoleDefault, UserLayout, UserPreference
from app.dashboard.tiles import (
    InvalidLayoutError,
    Tile,
    built_in_allowed,
    built_in_layout,
    checked_allowed,
    checked_layout,
    permitted,
    role_of,
)

Source = Literal["own", "role", "built_in"]
Currency = Literal["USD", "EUR"]
DEFAULT_CURRENCY: Currency = "USD"


@dataclass(frozen=True, slots=True, kw_only=True)
class LayoutInfo:
    """What a person sees: the tiles, the ones they may add, and where the layout comes from."""

    tiles: tuple[Tile, ...]
    allowed: tuple[str, ...]
    source: Source


@dataclass(frozen=True, slots=True, kw_only=True)
class RoleDefaultInfo:
    role: str
    tiles: tuple[Tile, ...]
    allowed: tuple[str, ...]
    changed: bool


def _tiles(rows: Sequence[dict[str, Any]]) -> tuple[Tile, ...]:
    return tuple(Tile(**{key: row[key] for key in ("id", "x", "y", "w", "h")}) for row in rows)


def _rows(tiles: Sequence[Tile]) -> list[dict[str, Any]]:
    return [asdict(tile) for tile in tiles]


class DashboardService:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def role_default(self, role: str) -> RoleDefaultInfo:
        """The default of a role: as management set it, else the built-in one."""
        async with self._db.transaction() as s:
            row = await s.get(RoleDefault, role)
        if row is None:
            return RoleDefaultInfo(
                role=role,
                tiles=built_in_layout(role),
                allowed=built_in_allowed(role),
                changed=False,
            )
        # Rights narrow what was stored, for example after a tile became management's.
        allowed = tuple(t for t in row.allowed if t in permitted(role))
        tiles = tuple(tile for tile in _tiles(row.tiles) if tile.id in allowed)
        return RoleDefaultInfo(role=role, tiles=tiles, allowed=allowed, changed=True)

    async def set_role_default(
        self, role: str, tiles: Sequence[Tile], allowed: Sequence[str]
    ) -> RoleDefaultInfo:
        """Raises InvalidLayoutError. People who arranged their own page keep it."""
        allowed_tiles = checked_allowed(role, allowed)
        layout = checked_layout(tiles, allowed_tiles)
        values = {"role": role, "tiles": _rows(layout), "allowed": list(allowed_tiles)}
        statement = insert(RoleDefault).values(values)
        statement = statement.on_conflict_do_update(
            index_elements=[RoleDefault.role],
            set_={"tiles": statement.excluded.tiles, "allowed": statement.excluded.allowed},
        )
        async with self._db.transaction() as s:
            await s.execute(statement)
        return await self.role_default(role)

    async def layout_for(self, user_id: uuid.UUID, roles: Collection[str]) -> LayoutInfo:
        role = role_of(roles)
        if role is None:
            return LayoutInfo(tiles=(), allowed=(), source="built_in")
        default = await self.role_default(role)
        async with self._db.transaction() as s:
            own = await s.get(UserLayout, user_id)
        if own is None:
            return LayoutInfo(
                tiles=default.tiles,
                allowed=default.allowed,
                source="role" if default.changed else "built_in",
            )
        # A tile management no longer allows disappears from the own page too.
        tiles = tuple(tile for tile in _tiles(own.tiles) if tile.id in default.allowed)
        return LayoutInfo(tiles=tiles, allowed=default.allowed, source="own")

    async def save_layout(
        self, user_id: uuid.UUID, roles: Collection[str], tiles: Sequence[Tile]
    ) -> LayoutInfo:
        """Raises InvalidLayoutError, also for a tile the person may not add."""
        role = role_of(roles)
        if role is None:
            msg = "Für diese Rolle gibt es keine Startseite."
            raise InvalidLayoutError(msg)
        default = await self.role_default(role)
        layout = checked_layout(tiles, default.allowed)
        statement = insert(UserLayout).values(user_id=user_id, tiles=_rows(layout))
        statement = statement.on_conflict_do_update(
            index_elements=[UserLayout.user_id], set_={"tiles": statement.excluded.tiles}
        )
        async with self._db.transaction() as s:
            await s.execute(statement)
        return await self.layout_for(user_id, roles)

    async def reset_layout(self, user_id: uuid.UUID, roles: Collection[str]) -> LayoutInfo:
        """Back to the default of the role; the chosen currency stays."""
        async with self._db.transaction() as s:
            await s.execute(delete(UserLayout).where(UserLayout.user_id == user_id))
        return await self.layout_for(user_id, roles)

    async def currency_of(self, user_id: uuid.UUID) -> Currency:
        async with self._db.transaction() as s:
            row = await s.get(UserPreference, user_id)
        return DEFAULT_CURRENCY if row is None else ("EUR" if row.currency == "EUR" else "USD")

    async def set_currency(self, user_id: uuid.UUID, currency: Currency) -> Currency:
        statement = insert(UserPreference).values(user_id=user_id, currency=currency)
        statement = statement.on_conflict_do_update(
            index_elements=[UserPreference.user_id], set_={"currency": statement.excluded.currency}
        )
        async with self._db.transaction() as s:
            await s.execute(statement)
        return currency

    async def export_person(self, user_id: uuid.UUID) -> dict[str, Any] | None:
        """The own layout and choices for the export per person (privacy)."""
        async with self._db.transaction() as s:
            layout = await s.get(UserLayout, user_id)
            preference = await s.get(UserPreference, user_id)
        if layout is None and preference is None:
            return None
        result: dict[str, Any] = {}
        if layout is not None:
            result |= {"tiles": layout.tiles, "updated_at": layout.updated_at.isoformat()}
        if preference is not None:
            result["currency"] = preference.currency
        return result

    async def delete_person(self, user_id: uuid.UUID) -> None:
        async with self._db.transaction() as s:
            await s.execute(delete(UserLayout).where(UserLayout.user_id == user_id))
            await s.execute(delete(UserPreference).where(UserPreference.user_id == user_id))
