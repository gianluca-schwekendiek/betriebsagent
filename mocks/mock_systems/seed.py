"""Reset the mock database to the fixed example data: `python -m mock_systems.seed`."""

import asyncio
import csv
import sys
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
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
)

type Rows = list[dict[str, Any]]
type SeedData = list[tuple[type[Base], Rows]]

# The reset drops schemas, so it only runs against these databases.
ALLOWED_DATABASES: Final = frozenset({"mocks", "mocks_test"})
# Reset to the seed data on every start. The mailbox has no seed data and keeps its messages:
# their numbers must never repeat, because the agent remembers how far it has read (0037).
RESET_SCHEMAS: Final = ("crm", "erp", "accounting", "tickets")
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
)

_CONVERTERS: Final[dict[type, Callable[[str], object]]] = {
    Decimal: Decimal,
    int: int,
    date: date.fromisoformat,
    datetime: datetime.fromisoformat,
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
        for model, rows in data:
            await connection.execute(insert(model), rows)


async def _run(settings: MockSettings, data: SeedData) -> None:
    engine = create_async_engine(settings.database_url())
    try:
        await reset_and_seed(engine, data)
    finally:
        await engine.dispose()


def main() -> int:
    settings = MockSettings()
    data = load_seed(settings.seed_dir)
    asyncio.run(_run(settings, data))
    for model, rows in data:
        sys.stdout.write(f"seeded {model.__table__}: {len(rows)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
