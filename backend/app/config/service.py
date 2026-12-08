"""Operating values an admin changed, and their history (decisions 0034, 0046).

Other modules never import this module: the API hands them a function for the current values.
"""

import logging
import uuid
from typing import Any, Final

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.keys import normalize, start_text, typed
from app.config.models import ConfigChange, ConfigEntry
from app.config.types import (
    CONFIG_KEYS,
    AssigneeErasure,
    Change,
    ChangeAction,
    ConfigConflictError,
    ConfigKey,
    StoredValue,
)
from app.core.db import Database
from app.core.settings import Settings

log = logging.getLogger("app.config")

# The lists of people, one per ticket system (08.12.2026).
_ASSIGNEE_KEYS: Final[tuple[ConfigKey, ...]] = (
    "ticket_assignees",
    "ticket_assignees_jira",
    "ticket_assignees_zammad",
)
_ERASED: Final = "[gelöscht]"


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

    async def export_assignee(self, name: str, base: Settings) -> dict[str, Any] | None:
        """Where a person of the lists of people appears (decision 0049), per list of a ticket
        system: only this person's ID, never the other people of a value. None if the person
        appears nowhere."""
        lists: dict[str, Any] = {}
        async with self._db.transaction() as s:
            for key in _ASSIGNEE_KEYS:
                found = await self._export_list(s, key, name, start_text(key, base))
                if found is not None:
                    lists[key] = found
        return {"name": name, "lists": lists} if lists else None

    @staticmethod
    async def _export_list(
        session: AsyncSession, key: ConfigKey, name: str, start: str
    ) -> dict[str, Any] | None:
        entry = await session.get(ConfigEntry, key)
        rows = await session.scalars(
            select(ConfigChange)
            .where(ConfigChange.key == key)
            .order_by(ConfigChange.changed_at, ConfigChange.id)
        )
        history = [
            {
                "changed_at": row.changed_at.isoformat(),
                "action": row.action,
                "id_before": _id_of(row.old_value, name),
                "id_after": _id_of(row.new_value, name),
            }
            for row in rows
            if _id_of(row.old_value, name) is not None or _id_of(row.new_value, name) is not None
        ]
        current = _id_of(entry.value if entry is not None else start, name)
        in_start = _id_of(start, name) is not None
        if current is None and not history and not in_start:
            return None
        return {"current_id": current, "in_start_value": in_start, "history": history}

    async def erase_assignee(self, name: str, base: Settings) -> AssigneeErasure:
        """Removes the person from the current value of every list and replaces it in the history
        by "[gelöscht]" (decision 0049). The runtime role may not change the history itself: a
        function of the schema owner does it. The new history entries do not name the person."""
        removed = in_start = False
        async with self._db.transaction() as s:
            for key in _ASSIGNEE_KEYS:
                start = start_text(key, base)
                in_start = in_start or _id_of(start, name) is not None
                entry = await s.get(ConfigEntry, key, with_for_update=True)
                value = entry.value if entry is not None else start
                if _id_of(value, name) is None:
                    continue
                removed = True
                pairs = _pairs(value)
                remaining = ",".join(f"{n}={i}" for n, i in pairs if n != name)
                redacted = ",".join(_ERASED if n == name else f"{n}={i}" for n, i in pairs)
                if entry is None:
                    s.add(ConfigEntry(key=key, value=remaining, changed_by=None))
                else:
                    entry.value = remaining
                    entry.changed_by = None
                s.add(_new_change(key, "set", redacted, remaining, None))
            statement = text("SELECT config.redact_assignee(:person)")
            changed = int((await s.execute(statement, {"person": name})).scalar_one())
        return AssigneeErasure(
            removed_from_current=removed, history_entries=changed, in_start_value=in_start
        )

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


def _pairs(value: str) -> list[tuple[str, str]]:
    """The Name=ID pairs of a value, also of an old one the rules of today would refuse."""
    pairs: list[tuple[str, str]] = []
    for pair in value.split(","):
        name, _, assignee_id = pair.partition("=")
        if name.strip():
            pairs.append((name.strip(), assignee_id.strip()))
    return pairs


def _id_of(value: str, name: str) -> str | None:
    return next((assignee_id for n, assignee_id in _pairs(value) if n == name), None)


def _new_change(
    key: str, action: ChangeAction, old: str, new: str, changed_by: uuid.UUID | None
) -> ConfigChange:
    return ConfigChange(key=key, action=action, old_value=old, new_value=new, changed_by=changed_by)
