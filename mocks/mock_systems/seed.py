"""Reset the mock database to the fixed example data: `python -m mock_systems.seed`.

With --keep-existing (on the server), only an empty database gets the example data.
"""

import argparse
import asyncio
import csv
import sys
from collections.abc import Callable, Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from mock_systems.config import MockSettings
from mock_systems.models import (
    AccountingDocument,
    AccountingDocumentLine,
    Base,
    CrmContact,
    ErpArticle,
    ErpPurchaseOrder,
    ErpPurchaseOrderLine,
    SupportTicket,
    ZammadArticle,
    ZammadTicket,
)

type Rows = list[dict[str, Any]]
type SeedData = list[tuple[type[Base], Rows]]

# The reset drops schemas, so it only runs against these databases.
ALLOWED_DATABASES: Final = frozenset({"mocks", "mocks_test"})
# Reset to the seed data on every start. The mailbox has no seed data and keeps its messages:
# their numbers must never repeat, because the agent remembers how far it has read (0037).
RESET_SCHEMAS: Final = ("crm", "erp", "accounting", "tickets", "zammad", "lexware", "gmail")
KEPT_SCHEMAS: Final = ("mail",)

# Parents before children.
SEED_FILES: Final[tuple[tuple[str, type[Base]], ...]] = (
    ("crm_contacts.csv", CrmContact),
    ("erp_articles.csv", ErpArticle),
    ("erp_purchase_orders.csv", ErpPurchaseOrder),
    ("erp_purchase_order_lines.csv", ErpPurchaseOrderLine),
    ("accounting_documents.csv", AccountingDocument),
    ("accounting_document_lines.csv", AccountingDocumentLine),
    ("tickets.csv", SupportTicket),
    ("zammad_tickets.csv", ZammadTicket),
    ("zammad_articles.csv", ZammadArticle),
)

# A mailbox from before decision 0060 had one `recipient` and no conversations. The kept schema is
# never dropped, so the columns change in place; all in the transaction of the seed.
MAILBOX_UPGRADE: Final = (
    "ALTER TABLE mail.messages ADD COLUMN recipients json",
    "UPDATE mail.messages SET recipients = json_build_array(recipient)",
    "ALTER TABLE mail.messages ALTER COLUMN recipients SET NOT NULL",
    "ALTER TABLE mail.messages DROP COLUMN recipient",
    "ALTER TABLE mail.messages ADD COLUMN cc json NOT NULL DEFAULT '[]'",
    "ALTER TABLE mail.messages ADD COLUMN thread_no varchar(20)",
    "UPDATE mail.messages SET thread_no = message_no",
    "ALTER TABLE mail.messages ALTER COLUMN thread_no SET NOT NULL",
    "ALTER TABLE mail.messages ADD COLUMN in_reply_to varchar(20)",
    "ALTER TABLE mail.messages ADD COLUMN bulk boolean NOT NULL DEFAULT false",
)

_CONVERTERS: Final[dict[type, Callable[[str], object]]] = {
    Decimal: Decimal,
    int: int,
    date: date.fromisoformat,
    datetime: datetime.fromisoformat,
    bool: {"true": True, "false": False}.__getitem__,
}


def _load_rows(path: Path, model: type[Base]) -> Rows:
    columns = model.__table__.columns
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            {
                name: _CONVERTERS.get(columns[name].type.python_type, str)(raw) if raw else None
                for name, raw in row.items()
            }
            for row in csv.DictReader(handle, strict=True)
        ]


def load_seed(seed_dir: Path) -> SeedData:
    return [(model, _load_rows(seed_dir / name, model)) for name, model in SEED_FILES]


# Added after the first upgrade (M4): labels of a message; also on a mailbox upgraded before.
MAILBOX_LABELS: Final = (
    "ALTER TABLE mail.messages ADD COLUMN IF NOT EXISTS labels json NOT NULL DEFAULT '[]'"
)
# The result of the sender check (decision 0063), for a mailbox from before it.
MAILBOX_AUTHENTICATED: Final = (
    "ALTER TABLE mail.messages ADD COLUMN IF NOT EXISTS authenticated boolean NOT NULL"
    " DEFAULT false"
)


async def upgrade_mailbox(connection: AsyncConnection) -> bool:
    """Brings a mailbox from before decision 0060 to the current columns; True if it did."""
    if await connection.scalar(
        text(
            "SELECT count(*) FROM information_schema.tables"
            " WHERE table_schema = 'mail' AND table_name = 'messages'"
        )
    ):
        await connection.execute(text(MAILBOX_LABELS))
        await connection.execute(text(MAILBOX_AUTHENTICATED))
    legacy = await connection.scalar(
        text(
            "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'mail'"
            " AND table_name = 'messages' AND column_name = 'recipient'"
        )
    )
    if not legacy:
        return False
    for statement in MAILBOX_UPGRADE:
        await connection.execute(text(statement))
    return True


async def reset_and_seed(engine: AsyncEngine, data: SeedData) -> None:
    """Runs in one transaction: readers see either the old or the new state."""
    if engine.url.database not in ALLOWED_DATABASES:
        msg = f"refusing to reset database {engine.url.database!r}"
        raise RuntimeError(msg)
    async with engine.begin() as connection:
        for schema in RESET_SCHEMAS:
            await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
            await connection.execute(CreateSchema(schema))
        for schema in KEPT_SCHEMAS:
            await connection.execute(CreateSchema(schema, if_not_exists=True))
        # Creates only what is missing, so the mailbox stays as it is.
        await connection.run_sync(Base.metadata.create_all)
        await upgrade_mailbox(connection)
        for model, rows in data:
            await connection.execute(insert(model), rows)


async def seed_if_empty(engine: AsyncEngine, data: SeedData) -> bool:
    """On the server (milestone 9): seed only a database without mock data, so that deploys and
    restores keep what the mock systems hold, such as the tickets of earlier cases."""
    async with engine.connect() as connection:
        tables = await connection.scalar(
            text("SELECT count(*) FROM information_schema.tables WHERE table_schema = ANY(:names)"),
            {"names": list(RESET_SCHEMAS)},
        )
    if tables:
        return False
    await reset_and_seed(engine, data)
    return True


async def seed_new_schemas(engine: AsyncEngine, data: SeedData) -> list[str]:
    """On the server: a system added after the first start (Zammad, decision 0053) gets its example
    data. The other systems keep theirs; returns the schemas that were seeded."""
    async with engine.begin() as connection:
        present = set(
            await connection.scalars(
                text(
                    "SELECT DISTINCT table_schema FROM information_schema.tables"
                    " WHERE table_schema = ANY(:names)"
                ),
                {"names": list(RESET_SCHEMAS)},
            )
        )
        missing = [schema for schema in RESET_SCHEMAS if schema not in present]
        for schema in missing:
            await connection.execute(CreateSchema(schema, if_not_exists=True))
        if missing:
            # Creates only what is missing, as in reset_and_seed.
            await connection.run_sync(Base.metadata.create_all)
        for model, rows in data:
            if model.__table__.schema in missing:
                await connection.execute(insert(model), rows)
    return missing


async def _run(settings: MockSettings, data: SeedData, *, keep_existing: bool) -> bool:
    engine = create_async_engine(settings.database_url())
    try:
        if keep_existing:
            if await seed_if_empty(engine, data):
                return True
            for schema in await seed_new_schemas(engine, data):
                sys.stdout.write(f"seeded new system {schema}\n")
            async with engine.begin() as connection:
                if await upgrade_mailbox(connection):
                    sys.stdout.write("upgraded mailbox to decision 0060\n")
            return False
        await reset_and_seed(engine, data)
        return True
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mock_systems.seed")
    parser.add_argument("--keep-existing", action="store_true", help="seed only an empty database")
    args = parser.parse_args(argv)
    settings = MockSettings()
    data = load_seed(settings.seed_dir)
    if not asyncio.run(_run(settings, data, keep_existing=args.keep_existing)):
        sys.stdout.write("existing mock data kept\n")
        return 0
    for model, rows in data:
        sys.stdout.write(f"seeded {model.__table__}: {len(rows)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
