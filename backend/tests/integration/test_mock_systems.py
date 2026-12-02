"""Mock systems against the Postgres test database (mocks_test), reset before every test."""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx2
import pytest
from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from mock_systems.config import MockSettings
from mock_systems.main import create_app
from mock_systems.seed import load_seed, reset_and_seed

pytestmark = pytest.mark.anyio

SEED_DIR = Path(__file__).resolve().parents[3] / "data" / "seed"
SETTINGS = MockSettings(
    db_name=os.environ.get("MOCKS_DB_NAME_TEST", "mocks_test"), seed_dir=SEED_DIR
)


async def _reset() -> None:
    engine = create_async_engine(SETTINGS.database_url())
    try:
        await reset_and_seed(engine, load_seed(SEED_DIR))
    finally:
        await engine.dispose()


@pytest.fixture
async def http() -> AsyncIterator[httpx2.AsyncClient]:
    await _reset()
    app = create_app(SETTINGS)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://mocks",
            headers={"X-Mock-Token": SETTINGS.read_secret("mocks_api_token")},
        ) as client,
    ):
        yield client


@pytest.mark.parametrize(
    "path",
    ["/crm/contacts", "/erp/articles", "/accounting/documents/D-6001", "/tickets/T-5001"],
)
async def test_every_system_requires_the_token(http: httpx2.AsyncClient, path: str) -> None:
    assert (await http.get(path)).status_code == 200
    assert (await http.get(path, headers={"X-Mock-Token": "wrong"})).status_code == 401
    del http.headers["X-Mock-Token"]
    assert (await http.get(path)).status_code == 401
    assert (await http.get("/health/ready")).status_code == 200


async def test_crm_get_search_and_not_found(http: httpx2.AsyncClient) -> None:
    contact = (await http.get("/crm/contacts/K-1001")).json()
    assert contact["company_name"] == "Musterbau Ahornweg GmbH"
    found = (await http.get("/crm/contacts", params={"q": "ahornweg"})).json()
    assert [item["contact_no"] for item in found["items"]] == ["K-1001"]
    # "%" is a literal character, not a wildcard.
    assert (await http.get("/crm/contacts", params={"q": "%"})).json() == {"items": []}
    assert (await http.get("/crm/contacts/K-9999")).status_code == 404


async def test_erp_amounts_are_strings(http: httpx2.AsyncClient) -> None:
    assert (await http.get("/erp/articles/A-3001")).json()["sales_price"] == "4.90"
    order = (await http.get("/erp/purchase-orders/PO-4001")).json()
    assert [line["sku"] for line in order["lines"]] == ["A-3001", "A-3003"]


async def test_accounting_find_by_number(http: httpx2.AsyncClient) -> None:
    response = await http.get("/accounting/documents", params={"number": "RE-2001-0901"})
    (document,) = response.json()["items"]
    assert document["doc_id"] == "D-6001"
    assert document["gross_total"] == "2653.70"
    assert len(document["lines"]) == 2


async def test_ticket_list_pages_through_all_tickets(http: httpx2.AsyncClient) -> None:
    first = (await http.get("/tickets", params={"limit": 5})).json()["items"]
    assert [item["ticket_no"] for item in first] == [f"T-500{i}" for i in range(1, 6)]
    rest = (await http.get("/tickets", params={"after": "T-5005", "limit": 100})).json()["items"]
    assert [item["ticket_no"] for item in rest][:2] == ["T-5006", "T-5007"]
    assert all("comments" in item for item in first + rest)
    assert (await http.get("/tickets", params={"limit": 0})).status_code == 422
    assert (await http.get("/tickets", params={"limit": 101})).status_code == 422


async def test_ticket_create_comment_and_change(http: httpx2.AsyncClient) -> None:
    created = await http.post("/tickets", json={"title": "Testticket"})
    assert created.status_code == 201
    assert created.json()["ticket_no"] == "T-5101"
    path = "/tickets/T-5101"
    comment = {"author": "agent", "body": "Hallo"}
    assert (await http.post(f"{path}/comments", json=comment)).status_code == 201
    change = {"state": "in_progress", "assignee": "support-1"}
    assert (await http.patch(path, json=change)).status_code == 200
    assert (await http.patch(path, json={"assignee": None})).status_code == 200
    ticket = (await http.get(path)).json()
    assert (ticket["state"], ticket["assignee"]) == ("in_progress", None)
    assert [item["body"] for item in ticket["comments"]] == ["Hallo"]
    assert ticket["updated_at"] > ticket["created_at"]


@pytest.mark.parametrize("body", [{}, {"state": None}, {"state": "unknown"}, {"title": "x"}])
async def test_ticket_patch_rejects_invalid_body(
    http: httpx2.AsyncClient, body: dict[str, str | None]
) -> None:
    assert (await http.patch("/tickets/T-5001", json=body)).status_code == 422


async def test_reset_restores_the_seed_state(http: httpx2.AsyncClient) -> None:
    before = (await http.get("/tickets/T-5004")).json()
    await http.patch("/tickets/T-5004", json={"state": "closed"})
    await http.post("/tickets", json={"title": "Testticket"})
    await _reset()
    assert (await http.get("/tickets/T-5004")).json() == before
    assert (await http.get("/tickets/T-5101")).status_code == 404
    recreated = await http.post("/tickets", json={"title": "Testticket"})
    assert recreated.json()["ticket_no"] == "T-5101"


async def test_reset_refuses_other_databases() -> None:
    engine = create_async_engine(make_url("postgresql+psycopg://x@localhost/business_agent"))
    with pytest.raises(RuntimeError, match="refusing to reset"):
        await reset_and_seed(engine, [])
    await engine.dispose()
