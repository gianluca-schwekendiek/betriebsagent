"""Contacts with levels (decision 0063): what the agent may use when it answers a mail."""

import uuid
from typing import Any, cast

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.contacts.models import ContactChange, ContactEntry
from app.contacts.types import (
    MAX_CUSTOMER_NAME,
    Change,
    ChangeAction,
    Contact,
    ContactConflictError,
    ContactExistsError,
    ContactLevel,
    ContactNotFoundError,
    SenderAccess,
    normalize_customer,
    normalize_pattern,
)
from app.core.db import Database

PUBLIC = SenderAccess(level="public")


def _contact(row: ContactEntry) -> Contact:
    return Contact(
        id=row.id,
        pattern=row.pattern,
        level=cast("ContactLevel", row.level),
        customer_id=row.customer_id,
        customer_name=row.customer_name,
        version=row.version,
        changed_by=row.changed_by,
        changed_at=row.changed_at,
    )


def _change(row: ContactChange) -> Change:
    return Change(
        id=row.id,
        pattern=row.pattern,
        action=cast("ChangeAction", row.action),
        old_level=cast("ContactLevel | None", row.old_level),
        new_level=cast("ContactLevel | None", row.new_level),
        old_customer_id=row.old_customer_id,
        new_customer_id=row.new_customer_id,
        changed_by=row.changed_by,
        changed_at=row.changed_at,
    )


def _name(value: str | None) -> str | None:
    text = " ".join((value or "").split())[:MAX_CUSTOMER_NAME]
    return text or None


def _sender(address: str) -> str | None:
    """The plain address in lower case, or None if it is none."""
    value = address.strip().lower()
    local, at, domain = value.rpartition("@")
    if not at or not local or not domain or any(c.isspace() for c in value):
        return None
    return value


class ContactService:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def entries(self) -> list[Contact]:
        """Domains and addresses in alphabetical order."""
        async with self._db.transaction() as s:
            rows = await s.scalars(select(ContactEntry).order_by(ContactEntry.pattern))
            return [_contact(row) for row in rows]

    async def create(
        self,
        *,
        pattern: str,
        level: ContactLevel,
        customer_id: str | None,
        customer_name: str | None,
        changed_by: uuid.UUID | None,
    ) -> Contact:
        """Raises InvalidContactError or ContactExistsError."""
        value = normalize_pattern(pattern)
        customer = normalize_customer(level, customer_id)
        async with self._db.transaction() as s:
            row = await s.scalar(
                insert(ContactEntry)
                .values(
                    id=uuid.uuid4(),
                    pattern=value,
                    level=level,
                    customer_id=customer,
                    customer_name=_name(customer_name) if customer else None,
                    version=1,
                    changed_by=changed_by,
                )
                .on_conflict_do_nothing(index_elements=[ContactEntry.pattern])
                .returning(ContactEntry)
            )
            if row is None:
                raise ContactExistsError(value)
            s.add(
                _new_change(value, "create", new_level=level, new_customer=customer, by=changed_by)
            )
            return _contact(row)

    async def update(
        self,
        contact_id: uuid.UUID,
        *,
        level: ContactLevel,
        customer_id: str | None,
        customer_name: str | None,
        expected_version: int,
        changed_by: uuid.UUID | None,
    ) -> Contact:
        """Raises InvalidContactError, ContactNotFoundError or ContactConflictError."""
        customer = normalize_customer(level, customer_id)
        async with self._db.transaction() as s:
            row = await s.get(ContactEntry, contact_id, with_for_update=True)
            if row is None:
                raise ContactNotFoundError(str(contact_id))
            if row.version != expected_version:
                raise ContactConflictError(str(contact_id))
            if row.level != level or row.customer_id != customer:
                s.add(
                    _new_change(
                        row.pattern,
                        "update",
                        old_level=cast("ContactLevel", row.level),
                        old_customer=row.customer_id,
                        new_level=level,
                        new_customer=customer,
                        by=changed_by,
                    )
                )
            row.level = level
            row.customer_id = customer
            row.customer_name = _name(customer_name) if customer else None
            row.version += 1
            row.changed_by = changed_by
            await s.flush()
            await s.refresh(row)
            return _contact(row)

    async def delete(
        self, contact_id: uuid.UUID, *, expected_version: int, changed_by: uuid.UUID | None
    ) -> None:
        """Raises ContactNotFoundError or ContactConflictError."""
        async with self._db.transaction() as s:
            row = await s.get(ContactEntry, contact_id, with_for_update=True)
            if row is None:
                raise ContactNotFoundError(str(contact_id))
            if row.version != expected_version:
                raise ContactConflictError(str(contact_id))
            s.add(
                _new_change(
                    row.pattern,
                    "delete",
                    old_level=cast("ContactLevel", row.level),
                    old_customer=row.customer_id,
                    by=changed_by,
                )
            )
            await s.delete(row)

    async def history(self, limit: int = 50) -> list[Change]:
        """The latest changes first."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(ContactChange)
                .order_by(ContactChange.changed_at.desc(), ContactChange.id)
                .limit(limit)
            )
            return [_change(row) for row in rows]

    async def access_for(self, sender: str, authenticated: bool) -> SenderAccess:
        """What applies to a mail of this sender. The address wins over its domain. A blocked
        entry applies always: someone who only claims the address gets nothing either. `own`
        needs a passed sender check of the mailbox, else only public knowledge applies."""
        address = _sender(sender)
        if address is None:
            return PUBLIC
        domain = f"@{address.rpartition('@')[2]}"
        async with self._db.transaction() as s:
            rows = list(
                await s.scalars(
                    select(ContactEntry).where(ContactEntry.pattern.in_((address, domain)))
                )
            )
        row = next((r for r in rows if r.pattern == address), None) or next(iter(rows), None)
        if row is None:
            return PUBLIC
        if row.level == "blocked":
            return SenderAccess(level="blocked")
        if row.level == "own" and authenticated and row.customer_id:
            return SenderAccess(level="own", customer_id=row.customer_id)
        return PUBLIC

    # ----- privacy ----------------------------------------------------------------------

    async def export_person(self, email: str) -> dict[str, Any] | None:
        """The entry of this exact address and its history; None if there is none. Domains are
        not a person's data and stay out."""
        address = _sender(email)
        if address is None:
            return None
        async with self._db.transaction() as s:
            row = await s.scalar(select(ContactEntry).where(ContactEntry.pattern == address))
            changes = list(
                await s.scalars(
                    select(ContactChange)
                    .where(ContactChange.pattern == address)
                    .order_by(ContactChange.changed_at, ContactChange.id)
                )
            )
        if row is None and not changes:
            return None
        return {
            "entry": None
            if row is None
            else {
                "pattern": row.pattern,
                "level": row.level,
                "customer_id": row.customer_id,
                "customer_name": row.customer_name,
                "changed_at": row.changed_at.isoformat(),
            },
            "history": [
                {
                    "action": c.action,
                    "old_level": c.old_level,
                    "new_level": c.new_level,
                    "old_customer_id": c.old_customer_id,
                    "new_customer_id": c.new_customer_id,
                    "changed_at": c.changed_at.isoformat(),
                }
                for c in changes
            ],
        }

    async def erase_person(self, email: str) -> int:
        """Deletes the entry of this exact address and its history. Returns the number of rows."""
        address = _sender(email)
        if address is None:
            return 0
        async with self._db.transaction() as s:
            entries = await s.execute(delete(ContactEntry).where(ContactEntry.pattern == address))
            changes = await s.execute(delete(ContactChange).where(ContactChange.pattern == address))
            return int(getattr(entries, "rowcount", 0) or 0) + int(
                getattr(changes, "rowcount", 0) or 0
            )

    async def export_by_actor(self, user_id: uuid.UUID) -> list[dict[str, Any]]:
        """Changes a person made, for the export of an account."""
        async with self._db.transaction() as s:
            rows = await s.scalars(
                select(ContactChange)
                .where(ContactChange.changed_by == user_id)
                .order_by(ContactChange.changed_at, ContactChange.id)
            )
            return [
                {
                    "pattern": row.pattern,
                    "action": row.action,
                    "old_level": row.old_level,
                    "new_level": row.new_level,
                    "changed_at": row.changed_at.isoformat(),
                }
                for row in rows
            ]


def _new_change(
    pattern: str,
    action: ChangeAction,
    *,
    old_level: ContactLevel | None = None,
    old_customer: str | None = None,
    new_level: ContactLevel | None = None,
    new_customer: str | None = None,
    by: uuid.UUID | None,
) -> ContactChange:
    return ContactChange(
        id=uuid.uuid4(),
        pattern=pattern,
        action=action,
        old_level=old_level,
        new_level=new_level,
        old_customer_id=old_customer,
        new_customer_id=new_customer,
        changed_by=by,
    )
