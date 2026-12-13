"""Mock systems against the Postgres test database (mocks_test), reset before every test."""

import base64
import hashlib
import os
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx2
import pytest
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from mock_systems.config import MockSettings
from mock_systems.main import create_app
from mock_systems.seed import (
    RESET_SCHEMAS,
    load_seed,
    reset_and_seed,
    seed_if_empty,
    seed_new_schemas,
    upgrade_mailbox,
)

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
    [
        "/crm/contacts",
        "/erp/articles",
        "/accounting/documents/D-6001",
        "/tickets/T-5001",
        "/mail/messages",
    ],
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


async def test_crm_finds_a_supplier_by_its_exact_tax_id(http: httpx2.AsyncClient) -> None:
    found = (await http.get("/crm/contacts", params={"q": "DE000002003"})).json()["items"]
    assert [(item["contact_no"], item["default_account"]) for item in found] == [("L-2003", "6800")]
    assert (await http.get("/crm/contacts", params={"q": "DE0000020"})).json() == {"items": []}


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
    assert (document["account"], document["file"]) == ("6815", None)


def _booking(number: str = "RE-2003-1120") -> dict[str, object]:
    return {
        "doc_number": number,
        "partner_no": "L-2003",
        "po_number": "PO-4007",
        "doc_date": "2026-11-20",
        "due_date": "2026-12-20",
        "net_total": "740.00",
        "tax_total": "140.60",
        "gross_total": "880.60",
        "currency": "EUR",
        "account": "6800",
        "lines": [
            {
                "line_text": "Versandkarton L",
                "quantity": 400,
                "unit_price": "1.05",
                "tax_rate": "19",
            }
        ],
        "file": {
            "file_name": "rechnung.xml",
            "media_type": "application/xml",
            "content": base64.b64encode(b"<Invoice/>").decode(),
        },
    }


async def test_accounting_books_an_invoice_and_files_its_original(
    http: httpx2.AsyncClient,
) -> None:
    response = await http.post("/accounting/documents", json=_booking())
    assert response.status_code == 201
    booked = response.json()
    assert (booked["doc_id"], booked["posting_state"], booked["account"]) == (
        "D-7001",
        "posted",
        "6800",
    )
    assert booked["file"] == {
        "file_name": "rechnung.xml",
        "media_type": "application/xml",
        "size": 10,
        "sha256": hashlib.sha256(b"<Invoice/>").hexdigest(),
    }
    assert [line["line_no"] for line in booked["lines"]] == [1]
    # The mock does not stop duplicates: detecting them is the workflow's job.
    found = await http.get("/accounting/documents", params={"number": "RE-2003-1120"})
    assert [item["doc_id"] for item in found.json()["items"]] == ["D-7001"]


@pytest.mark.parametrize(
    "change",
    [
        {"extra": "x"},
        {"file": None},
        {"file": {"file_name": "a", "media_type": "b", "content": ""}},
        {"file": {"file_name": "a", "media_type": "b", "content": "@@@"}},
    ],
)
async def test_accounting_rejects_invalid_bookings(
    http: httpx2.AsyncClient, change: dict[str, object]
) -> None:
    response = await http.post("/accounting/documents", json=_booking() | change)
    assert response.status_code == 422
    assert (await http.get("/accounting/documents/D-7001")).status_code == 404


def _number(message_no: str) -> int:
    return int(message_no.removeprefix("M-"))


async def _last_in_inbox(http: httpx2.AsyncClient) -> str | None:
    """The mailbox keeps its messages across a reset, so earlier tests and runs may have left
    more than one page of them."""
    last = None
    while page := (
        await http.get("/mail/messages", params={"after": last or "", "limit": 100})
    ).json()["items"]:
        last = page[-1]["message_no"]
    return last


async def test_mailbox_delivers_lists_and_drafts(http: httpx2.AsyncClient) -> None:
    last = await _last_in_inbox(http)
    pdf = b"%PDF-1.7 test"
    delivered = await http.post(
        "/mail/inbox",
        json={
            "sender": "l2003@lieferanten.beispiel.test",
            "subject": "Rechnung",
            "attachments": [
                {
                    "file_name": "rechnung.pdf",
                    "media_type": "application/pdf",
                    "content": base64.b64encode(pdf).decode(),
                }
            ],
        },
    )
    assert delivered.status_code == 201
    number = delivered.json()["message_no"]
    assert _number(number) >= 8001
    params = {"after": last} if last else {}
    listed = (await http.get("/mail/messages", params=params)).json()["items"]
    assert [item["message_no"] for item in listed] == [number]
    assert "content" not in listed[0]["attachments"][0]
    assert (await http.get("/mail/messages", params={"after": number})).json() == {"items": []}
    # Numbers in numeric order, not as text: M-8001 comes after M-999, so the page after M-999
    # starts with the first message of all (as text, "M-999" would sort after every "M-8…").
    first = (await http.get("/mail/messages", params={"limit": 1})).json()["items"]
    after_short = await http.get("/mail/messages", params={"after": "M-999", "limit": 1})
    assert after_short.json()["items"] == first
    message = (await http.get(f"/mail/messages/{number}")).json()
    (attachment,) = message["attachments"]
    assert base64.b64decode(attachment["content"]) == pdf
    assert attachment["sha256"] == hashlib.sha256(pdf).hexdigest()

    draft = {"recipients": ["l2003@lieferanten.beispiel.test"], "subject": "Frage", "body": "Text"}
    drafted = (await http.post("/mail/drafts", json=draft)).json()["message_no"]
    assert _number(drafted) == _number(number) + 1
    drafts = (await http.get("/mail/messages", params={"folder": "drafts", "limit": 100})).json()
    assert ("drafts", "Frage") in [(item["folder"], item["subject"]) for item in drafts["items"]]
    assert (await http.get("/mail/messages", params={"after": number})).json() == {"items": []}
    assert (await http.post("/mail/drafts", json=draft | {"cc": "x"})).status_code == 422
    assert (await http.get("/mail/messages/M-1")).status_code == 404


async def test_mailbox_sends_answers_in_the_conversation(http: httpx2.AsyncClient) -> None:
    """Decision 0060: a sent mail lands in `sent`; an answer joins the conversation."""
    incoming = {
        "sender": "kunde@beispiel.test",
        "cc": ["kollegin@beispiel.test"],
        "subject": "Frage zur Lieferung",
        "body": "Wann kommt die Ware?",
    }
    first = (await http.post("/mail/inbox", json=incoming)).json()
    assert first["thread_no"] == first["message_no"]
    assert (first["recipients"], first["cc"], first["bulk"]) == (
        ["postfach@agent.beispiel.test"],
        ["kollegin@beispiel.test"],
        False,
    )
    reply = {
        "recipients": ["kunde@beispiel.test"],
        "cc": ["kollegin@beispiel.test"],
        "subject": "Re: Frage zur Lieferung",
        "body": "Morgen.",
        "in_reply_to": first["message_no"],
    }
    sent = await http.post("/mail/sent", json=reply)
    assert sent.status_code == 201
    assert (sent.json()["folder"], sent.json()["thread_no"]) == ("sent", first["message_no"])
    assert sent.json()["in_reply_to"] == first["message_no"]
    listed = (await http.get("/mail/messages", params={"folder": "sent", "limit": 100})).json()
    assert sent.json()["message_no"] in [item["message_no"] for item in listed["items"]]
    # Sent mails are not part of the inbox the agent reads.
    inbox = (await http.get("/mail/messages", params={"after": first["message_no"]})).json()
    assert inbox == {"items": []}
    answer = incoming | {"in_reply_to": sent.json()["message_no"], "bulk": True, "labels": ["X"]}
    again = (await http.post("/mail/inbox", json=answer)).json()
    assert (again["thread_no"], again["bulk"]) == (first["message_no"], True)
    assert (first["labels"], again["labels"]) == ([], ["X"])
    unknown = await http.post("/mail/sent", json=reply | {"in_reply_to": "M-1"})
    assert unknown.status_code == 404
    assert (await http.post("/mail/sent", json=reply | {"recipients": []})).status_code == 422


async def test_a_mailbox_from_before_decision_0060_is_upgraded_in_place() -> None:
    """The kept schema had one `recipient`; the seed changes it in place, messages stay."""
    engine = create_async_engine(SETTINGS.database_url())
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            await connection.execute(text("DROP TABLE mail.attachments, mail.messages"))
            await connection.execute(
                text(
                    "CREATE TABLE mail.messages (message_no varchar(20) PRIMARY KEY,"
                    " folder varchar(10) NOT NULL, sender varchar(254) NOT NULL,"
                    " recipient varchar(254) NOT NULL, subject varchar(300) NOT NULL,"
                    " body text NOT NULL, created_at timestamptz NOT NULL)"
                )
            )
            await connection.execute(
                text(
                    "INSERT INTO mail.messages VALUES ('M-8001', 'drafts',"
                    " 'postfach@agent.beispiel.test', 'a@b.test', 'Frage', 'Text', now())"
                )
            )
            assert await upgrade_mailbox(connection)
            row = (
                await connection.execute(
                    text(
                        "SELECT recipients, cc, thread_no, in_reply_to, bulk, authenticated"
                        " FROM mail.messages"
                    )
                )
            ).one()
            assert tuple(row) == (["a@b.test"], [], "M-8001", None, False, False)
            assert not await upgrade_mailbox(connection)
            await transaction.rollback()
    finally:
        await engine.dispose()


async def test_a_reset_keeps_the_mailbox(http: httpx2.AsyncClient) -> None:
    message = {"sender": "a@lieferanten.beispiel.test", "subject": "Rechnung"}
    first = (await http.post("/mail/inbox", json=message)).json()["message_no"]
    await _reset()
    assert (await http.get(f"/mail/messages/{first}")).status_code == 200
    second = (await http.post("/mail/inbox", json=message)).json()["message_no"]
    assert _number(second) > _number(first)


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


async def test_the_server_seeds_only_an_empty_database(http: httpx2.AsyncClient) -> None:
    """--keep-existing (compose.prod.yml): deploys and restores keep the tickets."""
    created = (await http.post("/tickets", json={"title": "Testticket"})).json()["ticket_no"]
    engine = create_async_engine(SETTINGS.database_url())
    try:
        assert not await seed_if_empty(engine, load_seed(SEED_DIR))
        assert (await http.get(f"/tickets/{created}")).status_code == 200
        async with engine.begin() as connection:
            for schema in RESET_SCHEMAS:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        assert await seed_if_empty(engine, load_seed(SEED_DIR))
    finally:
        await engine.dispose()
    assert (await http.get("/tickets/T-5004")).status_code == 200
    assert (await http.get(f"/tickets/{created}")).status_code == 404


async def test_reset_refuses_other_databases() -> None:
    engine = create_async_engine(make_url("postgresql+psycopg://x@localhost/business_agent"))
    with pytest.raises(RuntimeError, match="refusing to reset"):
        await reset_and_seed(engine, [])
    await engine.dispose()


async def test_a_system_added_later_is_seeded_on_the_server(http: httpx2.AsyncClient) -> None:
    """Zammad came after the first start (decision 0053): the server seeds it, the rest stays."""
    created = (await http.post("/tickets", json={"title": "Testticket"})).json()["ticket_no"]
    engine = create_async_engine(SETTINGS.database_url())
    try:
        assert await seed_new_schemas(engine, load_seed(SEED_DIR)) == []
        async with engine.begin() as connection:
            await connection.execute(text('DROP SCHEMA "zammad" CASCADE'))
        assert not await seed_if_empty(engine, load_seed(SEED_DIR))
        assert await seed_new_schemas(engine, load_seed(SEED_DIR)) == ["zammad"]
    finally:
        await engine.dispose()
    assert (await http.get(f"/tickets/{created}")).status_code == 200
    zammad = {"Authorization": f"Token token={SETTINGS.read_secret('mocks_api_token')}"}
    assert (await http.get("/zammad/api/v1/tickets/1", headers=zammad)).status_code == 200


@pytest.fixture
def zammad(http: httpx2.AsyncClient) -> httpx2.AsyncClient:
    """Zammad's header instead of X-Mock-Token."""
    token = http.headers.pop("X-Mock-Token")
    http.headers["Authorization"] = f"Token token={token}"
    return http


async def test_zammad_requires_its_token_header(zammad: httpx2.AsyncClient) -> None:
    path = "/zammad/api/v1/tickets/1"
    assert (await zammad.get(path)).status_code == 200
    token = zammad.headers["Authorization"].removeprefix("Token token=")
    for header in ("Token token=wrong", f"Bearer {token}", token, ""):
        assert (await zammad.get(path, headers={"Authorization": header})).status_code == 401
    assert (
        await zammad.get(path, headers={"X-Mock-Token": token, "Authorization": ""})
    ).status_code == 401


async def test_zammad_reads_a_ticket_with_its_articles(zammad: httpx2.AsyncClient) -> None:
    ticket = (await zammad.get("/zammad/api/v1/tickets/1", params={"expand": "true"})).json()
    assert (ticket["number"], ticket["state"], ticket["priority"], ticket["owner_id"]) == (
        "31001",
        "open",
        "3 high",
        3,
    )
    articles = (await zammad.get("/zammad/api/v1/ticket_articles/by_ticket/1")).json()
    assert [(a["id"], a["internal"], a["sender"]) for a in articles] == [
        (1, False, "Customer"),
        (2, True, "Agent"),
    ]
    assert (await zammad.get("/zammad/api/v1/tickets/999")).status_code == 404
    assert (await zammad.get("/zammad/api/v1/ticket_articles/by_ticket/999")).status_code == 404


async def test_zammad_lists_tickets_from_an_id_on(zammad: httpx2.AsyncClient) -> None:
    """The one search the template sends (08.12.2026): by ID ascending, page by page."""
    search = "/zammad/api/v1/tickets/search"
    params = {"query": "id:[2 TO *]", "sort_by": "id", "order_by": "asc", "per_page": "2"}
    first = (await zammad.get(search, params={**params, "expand": "true"})).json()
    assert [(t["id"], t["state"], t["priority"]) for t in first] == [
        (2, "new", "2 normal"),
        (3, "closed", "2 normal"),
    ]
    second = (await zammad.get(search, params={**params, "page": "2"})).json()
    # Tickets created by other tests may follow.
    assert second[0]["id"] == 4
    after = {**params, "query": "id:[10000000000 TO *]"}
    assert (await zammad.get(search, params=after)).json() == []
    for wrong in ({"query": "title:Drucker"}, {"per_page": "500"}, {"sort_by": "title"}):
        assert (await zammad.get(search, params={**params, **wrong})).status_code == 422


async def test_zammad_creates_notes_and_updates(zammad: httpx2.AsyncClient) -> None:
    body = {"title": "Neu", "priority": "1 low", "article": {"body": "Text", "type": "note"}}
    created = await zammad.post("/zammad/api/v1/tickets", json=body)
    assert created.status_code == 201
    ticket = created.json()
    assert (ticket["id"], ticket["number"], ticket["state"], ticket["owner_id"]) == (
        101,
        "31101",
        "new",
        1,
    )
    note = {"ticket_id": 101, "body": "Intern", "type": "note", "internal": True}
    article = await zammad.post("/zammad/api/v1/ticket_articles", json=note)
    assert article.status_code == 201
    assert (article.json()["ticket_id"], article.json()["sender"]) == (101, "Agent")
    changed = await zammad.put(
        "/zammad/api/v1/tickets/101", json={"state": "closed", "owner_id": 3}
    )
    assert (changed.json()["state"], changed.json()["owner_id"]) == ("closed", 3)
    bodies = [
        a["body"] for a in (await zammad.get("/zammad/api/v1/ticket_articles/by_ticket/101")).json()
    ]
    assert bodies == ["Text", "Intern"]
    assert (await zammad.put("/zammad/api/v1/tickets/101", json={})).status_code == 422
    assert (
        await zammad.put("/zammad/api/v1/tickets/101", json={"state": "erledigt"})
    ).status_code == 422
    missing = {"ticket_id": 999, "body": "x"}
    assert (await zammad.post("/zammad/api/v1/ticket_articles", json=missing)).status_code == 404


# ----- ERPNext (decision 0055) ---------------------------------------------------------


@pytest.fixture
def erpnext(http: httpx2.AsyncClient) -> httpx2.AsyncClient:
    """Frappe's header instead of X-Mock-Token: API key `mock`, the mocks' token as secret."""
    token = http.headers.pop("X-Mock-Token")
    http.headers["Authorization"] = f"token mock:{token}"
    return http


async def test_erpnext_requires_its_token_header(erpnext: httpx2.AsyncClient) -> None:
    path = "/erpnext/api/resource/Item/A-3007"
    assert (await erpnext.get(path)).status_code == 200
    token = erpnext.headers["Authorization"].removeprefix("token mock:")
    for header in ("token mock:wrong", f"token other:{token}", f"Bearer {token}", token, ""):
        assert (await erpnext.get(path, headers={"Authorization": header})).status_code == 401


async def test_erpnext_serves_the_orders_of_the_mock_erp_with_named_suppliers(
    erpnext: httpx2.AsyncClient,
) -> None:
    order = (await erpnext.get("/erpnext/api/resource/Purchase Order/PO-4007")).json()["data"]
    assert (order["name"], order["supplier"], order["status"]) == (
        "PO-4007",
        "Verpackung Testsee KG",
        "To Receive and Bill",
    )
    assert [(i["item_code"], i["qty"], i["rate"]) for i in order["items"]] == [
        ("A-3007", 400, 1.05),
        ("A-3008", 40, 8.0),
    ]
    supplier = (await erpnext.get("/erpnext/api/resource/Supplier/Verpackung Testsee KG")).json()
    assert supplier["data"]["tax_id"] == "DE000002003"
    closed = (await erpnext.get("/erpnext/api/resource/Purchase Order/PO-4001")).json()["data"]
    assert closed["status"] == "To Bill"
    for path in ("Purchase Order/PO-0", "Supplier/Unbekannt GmbH", "Item/A-0"):
        assert (await erpnext.get(f"/erpnext/api/resource/{path}")).status_code == 404


async def test_erpnext_lists_prices_and_bins_by_filters(erpnext: httpx2.AsyncClient) -> None:
    filters = '[["item_code", "=", "A-3008"], ["selling", "=", 1]]'
    prices = await erpnext.get(
        "/erpnext/api/resource/Item Price",
        params={"fields": '["price_list_rate","currency"]', "filters": filters},
    )
    assert prices.json() == {"data": [{"price_list_rate": 12.5, "currency": "EUR"}]}
    bins = await erpnext.get(
        "/erpnext/api/resource/Bin",
        params={"fields": '["actual_qty"]', "filters": '[["item_code", "=", "A-3008"]]'},
    )
    assert bins.json() == {"data": [{"actual_qty": 140.0}]}
    unknown = await erpnext.get(
        "/erpnext/api/resource/Bin", params={"filters": '[["item_code", "=", "A-0"]]'}
    )
    assert unknown.json() == {"data": []}
    assert (
        await erpnext.get("/erpnext/api/resource/Bin", params={"filters": "kein json"})
    ).status_code == 417


# ----- HubSpot (decision 0055) ---------------------------------------------------------

HUBSPOT = "/hubspot/crm/objects/2026-09/companies"


@pytest.fixture
def hubspot(http: httpx2.AsyncClient) -> httpx2.AsyncClient:
    """A service key as bearer instead of X-Mock-Token: the mocks' token."""
    token = http.headers.pop("X-Mock-Token")
    http.headers["Authorization"] = f"Bearer {token}"
    return http


async def test_hubspot_requires_its_bearer_key(hubspot: httpx2.AsyncClient) -> None:
    assert (await hubspot.get(f"{HUBSPOT}/2003")).status_code == 200
    token = hubspot.headers["Authorization"].removeprefix("Bearer ")
    for header in ("Bearer wrong", f"token mock:{token}", token, ""):
        response = await hubspot.get(f"{HUBSPOT}/2003", headers={"Authorization": header})
        assert response.status_code == 401


async def test_hubspot_reads_a_company_with_the_properties_asked_for(
    hubspot: httpx2.AsyncClient,
) -> None:
    asked = {"properties": "name,ust_idnr,x"}
    company = (await hubspot.get(f"{HUBSPOT}/2003", params=asked)).json()
    assert company["id"] == "2003"
    assert company["properties"] == {
        "createdate": "2026-09-01T08:00:00.000Z",
        "hs_lastmodifieddate": "2026-09-01T08:00:00.000Z",
        "hs_object_id": "2003",
        "name": "Verpackung Testsee KG",
        "ust_idnr": "DE000002003",
    }
    missing = await hubspot.get(f"{HUBSPOT}/1")
    assert (missing.status_code, missing.json()["category"]) == (404, "OBJECT_NOT_FOUND")


async def test_hubspot_search_joins_groups_by_or_and_ignores_case(
    hubspot: httpx2.AsyncClient,
) -> None:
    def groups(vat_id: str, name: str) -> dict[str, Any]:
        return {
            "filterGroups": [
                {"filters": [{"propertyName": "ust_idnr", "operator": "EQ", "value": vat_id}]},
                {
                    "filters": [
                        {"propertyName": "name", "operator": "CONTAINS_TOKEN", "value": name}
                    ]
                },
            ],
            "properties": ["name", "type"],
            "limit": 5,
        }

    found = (await hubspot.post(f"{HUBSPOT}/search", json=groups("de000002003", "*nichts*"))).json()
    assert [(c["id"], c["properties"]["type"]) for c in found["results"]] == [("2003", "VENDOR")]
    named = (await hubspot.post(f"{HUBSPOT}/search", json=groups("x", "*TESTSEE*"))).json()
    assert [c["id"] for c in named["results"]] == ["2003"]
    bad = {
        "filterGroups": [{"filters": [{"propertyName": "name", "operator": "GT", "value": "a"}]}]
    }
    assert (await hubspot.post(f"{HUBSPOT}/search", json=bad)).status_code == 400


# ----- Lexware Office (decision 0055) --------------------------------------------------

LEXWARE = "/lexware/v1"
L_2003 = "3637de31-7561-5fe2-998a-b9b279309108"
PORTO = "a5f3c3a0-6800-4c6e-9d1e-000000006800"


@pytest.fixture
def lexware(http: httpx2.AsyncClient) -> httpx2.AsyncClient:
    """The API key as bearer instead of X-Mock-Token: the mocks' token."""
    token = http.headers.pop("X-Mock-Token")
    http.headers["Authorization"] = f"Bearer {token}"
    return http


def _voucher(**changes: Any) -> dict[str, Any]:
    voucher: dict[str, Any] = {
        "type": "purchaseinvoice",
        "voucherNumber": "MOCK-1",
        "voucherDate": "2026-11-20",
        "dueDate": "2026-12-20",
        "totalGrossAmount": 880.60,
        "totalTaxAmount": 140.60,
        "taxType": "net",
        "useCollectiveContact": False,
        "contactId": L_2003,
        "remark": "Bestellung PO-4007",
        "voucherItems": [
            {"amount": 740.00, "taxAmount": 140.60, "taxRatePercent": 19, "categoryId": PORTO}
        ],
    }
    return voucher | changes


async def test_lexware_requires_its_bearer_key(lexware: httpx2.AsyncClient) -> None:
    assert (await lexware.get(f"{LEXWARE}/posting-categories")).status_code == 200
    for header in ("Bearer wrong", "token mock:x", ""):
        response = await lexware.get(f"{LEXWARE}/contacts", headers={"Authorization": header})
        assert response.status_code == 401


async def test_lexware_books_a_voucher_that_adds_up_and_files_its_original_once(
    lexware: httpx2.AsyncClient,
) -> None:
    created = await lexware.post(f"{LEXWARE}/vouchers", json=_voucher())
    assert created.status_code == 200, created.text
    voucher_id = created.json()["id"]
    upload = await lexware.post(
        f"{LEXWARE}/vouchers/{voucher_id}/files",
        files={"file": ("rechnung.xml", b"<x/>", "application/xml")},
    )
    assert (upload.status_code, upload.json()["voucherId"]) == (202, voucher_id)
    again = await lexware.post(
        f"{LEXWARE}/vouchers/{voucher_id}/files",
        files={"file": ("kopie.xml", b"<x/>", "application/xml")},
    )
    # The same file: the ID of the one already there (checksum).
    assert again.json()["id"] == upload.json()["id"]
    voucher = (await lexware.get(f"{LEXWARE}/vouchers/{voucher_id}")).json()
    assert (voucher["voucherNumber"], voucher["contactId"], voucher["contactName"]) == (
        "MOCK-1",
        L_2003,
        "Verpackung Testsee KG",
    )
    assert (voucher["voucherDate"], voucher["totalGrossAmount"], voucher["files"]) == (
        "2026-11-20T00:00:00.000+01:00",
        880.6,
        [upload.json()["id"]],
    )
    listed = await lexware.get(
        f"{LEXWARE}/voucherlist",
        params={
            "voucherType": "purchaseinvoice",
            "voucherStatus": "any",
            "voucherNumber": "MOCK-1",
        },
    )
    assert [(v["id"], v["contactId"]) for v in listed.json()["content"]] == [(voucher_id, L_2003)]


@pytest.mark.parametrize(
    ("changes", "source"),
    [
        # 740.00 at 19 % is 140.60 (column method), not 140.59.
        (
            {
                "totalTaxAmount": 140.59,
                "totalGrossAmount": 880.59,
                "voucherItems": [
                    {
                        "amount": 740.0,
                        "taxAmount": 140.59,
                        "taxRatePercent": 19,
                        "categoryId": PORTO,
                    }
                ],
            },
            "totalGrossAmount",
        ),
        ({"totalGrossAmount": 880.61}, "totalGrossAmount"),
        ({"contactId": "00000000-0000-4000-8000-000000000001"}, "contactId"),
        ({"id": "x"}, "id"),
        ({"taxType": "gross"}, "type"),
        (
            {
                "voucherItems": [
                    {"amount": 740.0, "taxAmount": 140.6, "taxRatePercent": 19, "categoryId": "x"}
                ]
            },
            "voucherItems",
        ),
    ],
)
async def test_lexware_refuses_a_voucher_that_does_not_add_up(
    lexware: httpx2.AsyncClient, changes: dict[str, Any], source: str
) -> None:
    refused = await lexware.post(f"{LEXWARE}/vouchers", json=_voucher(**changes))
    assert refused.status_code == 406
    assert refused.json()["IssueList"][0]["source"] == source


async def test_lexware_lists_vendors_and_files_only_known_types(
    lexware: httpx2.AsyncClient,
) -> None:
    vendors = (
        await lexware.get(f"{LEXWARE}/contacts", params={"vendor": "true", "size": 250})
    ).json()
    assert all("vendor" in c["roles"] for c in vendors["content"])
    l_2003 = next(c for c in vendors["content"] if c["id"] == L_2003)
    assert (l_2003["company"]["vatRegistrationId"], l_2003["roles"]["vendor"]["number"]) == (
        "DE000002003",
        2003,
    )
    assert (await lexware.get(f"{LEXWARE}/contacts", params={"name": "ab"})).status_code == 400
    missing = await lexware.get(f"{LEXWARE}/vouchers/00000000-0000-4000-8000-000000000000")
    assert missing.status_code == 404
    created = (
        await lexware.post(f"{LEXWARE}/vouchers", json=_voucher(voucherNumber="MOCK-2"))
    ).json()
    text = await lexware.post(
        f"{LEXWARE}/vouchers/{created['id']}/files",
        files={"file": ("x.txt", b"text", "text/plain")},
    )
    assert text.status_code == 406


# ----- Gmail (decision 0060) --------------------------------------------------------------


async def test_gmail_sign_in_hands_out_a_code_and_a_token(http: httpx2.AsyncClient) -> None:
    back = await http.get(
        "/gmail/authorize",
        params={
            "redirect_uri": "https://localhost:8443/cb",
            "state": "s1",
            "response_type": "code",
        },
        follow_redirects=False,
    )
    assert back.status_code == 302
    assert back.headers["location"] == "https://localhost:8443/cb?code=mock-code&state=s1"
    form = {"code": "mock-code", "client_id": "c", "client_secret": "s"}
    token = await http.post(
        "/gmail/token",
        content=urlencode(form | {"grant_type": "authorization_code"}),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert token.status_code == 200
    assert token.json()["refresh_token"] == "mock-refresh-token"
    wrong = await http.post(
        "/gmail/token",
        content=urlencode(form | {"grant_type": "authorization_code", "code": "x"}),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert (wrong.status_code, wrong.json()) == (400, {"error": "invalid_grant"})


async def test_gmail_lists_reads_and_sends_like_the_api(http: httpx2.AsyncClient) -> None:
    bearer = {"Authorization": f"Bearer {SETTINGS.read_secret('mocks_api_token')}"}
    api = "/gmail/gmail/v1/users/me"
    assert (await http.get(f"{api}/profile")).status_code == 401
    start = int(time.time()) - 1
    pdf = b"%PDF-1.7 test"
    delivered = await http.post(
        "/gmail/test/deliver",
        json={
            "sender": "Kunde <kunde@beispiel.test>",
            "subject": "Größenfrage",
            "body": "Wann kommt die Ware? Grüße",
            "labels": ["INBOX", "Label_1"],
            "attachments": [
                {
                    "filename": "rechnung.pdf",
                    "mime_type": "application/pdf",
                    "content": base64.b64encode(pdf).decode(),
                }
            ],
        },
    )
    assert delivered.status_code == 201
    number = delivered.json()["id"]
    listed = (
        await http.get(f"{api}/messages", params={"q": f"in:inbox after:{start}"}, headers=bearer)
    ).json()
    assert [m["id"] for m in listed["messages"]] == [number]
    future = (
        await http.get(f"{api}/messages", params={"q": "after:9999999999"}, headers=bearer)
    ).json()
    assert future == {"resultSizeEstimate": 0}
    full = (await http.get(f"{api}/messages/{number}", headers=bearer)).json()
    assert full["labelIds"] == ["INBOX", "Label_1"]
    headers = {h["name"]: h["value"] for h in full["payload"]["headers"]}
    assert headers["Subject"] == "Größenfrage"
    text, attachment = full["payload"]["parts"]
    data = text["body"]["data"]
    assert (
        base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode()
        == "Wann kommt die Ware? Grüße"
    )
    content = (
        await http.get(
            f"{api}/messages/{number}/attachments/{attachment['body']['attachmentId']}",
            headers=bearer,
        )
    ).json()["data"]
    assert base64.urlsafe_b64decode(content + "=" * (-len(content) % 4)) == pdf
    labels = (await http.get(f"{api}/labels", headers=bearer)).json()["labels"]
    assert {"id": "Label_1", "name": "Rechnungen", "type": "user"} in labels
    assert (await http.get(f"{api}/messages/0000000000000000", headers=bearer)).status_code == 404

    mime = (
        "To: kunde@beispiel.test\r\nCc: kollegin@beispiel.test\r\n"
        "Subject: =?UTF-8?B?" + base64.b64encode("Re: Größenfrage".encode()).decode() + "?=\r\n"
        f"In-Reply-To: {headers['Message-ID']}\r\nMIME-Version: 1.0\r\n"
        "Content-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n"
        + base64.b64encode("Morgen. Grüße".encode()).decode()
    )
    raw = base64.urlsafe_b64encode(mime.encode()).decode().rstrip("=")
    sent = (
        await http.post(
            f"{api}/messages/send", json={"raw": raw, "threadId": full["threadId"]}, headers=bearer
        )
    ).json()
    assert (sent["threadId"], sent["labelIds"]) == (full["threadId"], ["SENT"])
    stored = (await http.get(f"{api}/messages/{sent['id']}", headers=bearer)).json()
    stored_headers = {h["name"]: h["value"] for h in stored["payload"]["headers"]}
    assert (stored_headers["Subject"], stored_headers["Cc"]) == (
        "Re: Größenfrage",
        "kollegin@beispiel.test",
    )
    body = stored["payload"]["parts"][0]["body"]["data"]
    assert (
        base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode().strip() == "Morgen. Grüße"
    )
    draft = await http.post(f"{api}/drafts", json={"message": {"raw": raw}}, headers=bearer)
    assert draft.json()["message"]["labelIds"] == ["DRAFT"]
    unknown = await http.post(
        f"{api}/messages/send", json={"raw": raw, "threadId": "ffffffffffffffff"}, headers=bearer
    )
    assert unknown.status_code == 404
