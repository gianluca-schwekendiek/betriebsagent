"""Operating values an admin changed, and their history (decisions 0034, 0046).

Other modules never import this module: the API hands them a function for the current values.
"""

import logging
import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.config.keys import normalize, start_text, typed
from app.config.models import ConfigChange, ConfigEntry
from app.config.types import (
    CONFIG_KEYS,
    Change,
    ChangeAction,
    ConfigConflictError,
    ConfigKey,
    StoredValue,
)
from app.core.db import Database
from app.core.settings import Settings

log = logging.getLogger("app.config")


def _change(row: ConfigChange) -> Change:
    action: ChangeAction = "reset" if row.action == "reset" else "set"
    return Change(
        id=row.id,
        key=row.key,
        action=action,
        old_value=row.old_value,
        new_value=row.new_value,
        changed_by=row.changed_by,
        changed_at=row.changed_at,
    )


class ConfigService:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def stored(self) -> dict[str, StoredValue]:
        """The changed values; keys without a row keep their start value."""
        async with self._db.transaction() as s:
            rows = await s.scalars(select(ConfigEntry))
            return {
                row.key: StoredValue(
                    value=row.value, changed_by=row.changed_by, changed_at=row.changed_at
                )
                for row in rows
            }

    async def current(self, base: Settings) -> Settings:
        """The start values with the changed ones, read anew at every call (no cache)."""
        stored = await self.stored()
        update: dict[str, object] = {}
        for key in CONFIG_KEYS:
            if key not in stored:
                continue
            try:
                update[key] = typed(key, stored[key].value)
            except ValueError, ArithmeticError:
                # Only possible after a change of the rules: the start value applies.
                log.error("config value ignored key=%s", key)
        return base.model_copy(update=update) if update else base

    async def set(
        self,
        key: ConfigKey,
        raw: str,
        *,
        expected: str,
        base: Settings,
        changed_by: uuid.UUID | None,
    ) -> str:
        """Stores a checked value; `expected` is the value the person saw.

        Raises InvalidConfigValueError or ConfigConflictError. Returns the stored text.
        """
        new = normalize(key, raw, base)
        async with self._db.transaction() as s:
            entry = await s.get(ConfigEntry, key, with_for_update=True)
            old = entry.value if entry is not None else start_text(key, base)
            if expected != old:
                raise ConfigConflictError(key)
            if new == old:
                return new
            if entry is None:
                inserted = await s.scalar(
                    insert(ConfigEntry)
                    .values(key=key, value=new, changed_by=changed_by)
                    .on_conflict_do_nothing()
                    .returning(ConfigEntry.key)
                )
                if inserted is None:  # stored by someone else meanwhile
                    raise ConfigConflictError(key)
            else:
                entry.value = new
                entry.changed_by = changed_by
            s.add(_new_change(key, "set", old, new, changed_by))
        return new

    async def reset(
        self, key: ConfigKey, *, expected: str, base: Settings, changed_by: uuid.UUID | None
    ) -> str:
        """Back to the start value from `.env`. Raises ConfigConflictError; returns that value."""
        start = start_text(key, base)
        async with self._db.transaction() as s:
            entry = await s.get(ConfigEntry, key, with_for_update=True)
            old = entry.value if entry is not None else start
            if expected != old:
                raise ConfigConflictError(key)
            if entry is None:
                return start
            await s.delete(entry)
            s.add(_new_change(key, "reset", old, start, changed_by))
        return start

    async def record(self, key: str, old: str, new: str, *, changed_by: uuid.UUID | None) -> None:
        """A change of a value another module keeps, such as the retention period."""
        async with self._db.transaction() as s:
            s.add(_new_change(key, "set", old, new, changed_by))

    async def delete_expired_changes(self, days: int) -> int:
        """Entries older than `days` (decision 0049). The runtime role may not delete them
        itself: a function of the schema owner does it. Returns the number of deleted entries."""
        async with self._db.transaction() as s:
            statement = text("SELECT config.delete_expired_changes(:days)")
            return int((await s.execute(statement, {"days": days})).scalar_one())

    async def history(self, limit: int = 50) -> list[Change]:
        """The latest changes first."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(ConfigChange)
                .order_by(ConfigChange.changed_at.desc(), ConfigChange.id)
                .limit(limit)
            )
            return [_change(row) for row in rows]

    async def export_by_actor(self, user_id: uuid.UUID) -> list[dict[str, Any]]:
        """The changes the person made, for the export per person."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(ConfigChange)
                .where(ConfigChange.changed_by == user_id)
                .order_by(ConfigChange.changed_at, ConfigChange.id)
            )
            return [
                {
                    "key": row.key,
                    "action": row.action,
                    "old_value": row.old_value,
                    "new_value": row.new_value,
                    "changed_at": row.changed_at.isoformat(),
                }
                for row in rows
            ]


def _new_change(
    key: str, action: ChangeAction, old: str, new: str, changed_by: uuid.UUID | None
) -> ConfigChange:
    return ConfigChange(key=key, action=action, old_value=old, new_value=new, changed_by=changed_by)
