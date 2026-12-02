"""Connector end to end: connector -> n8n -> mock systems (acceptance of milestone 2)."""

import time
from decimal import Decimal

import pytest

from app.connectors import cli
from app.connectors.interface import (
    InvalidRequestError,
    NotFoundError,
    TicketDraft,
    TicketUpdate,
    WriteNotExecutedError,
    open_reader,
    open_writer,
)
from app.core.settings import Settings

ACTIVATION_TIMEOUT_SECONDS = 60


@pytest.fixture(scope="module", autouse=True)
def pipelines_active() -> None:
    """A running n8n activates newly published workflows with a short delay."""
    deadline = time.monotonic() + ACTIVATION_TIMEOUT_SECONDS
    for argv in (
        ["get-contact", "--system", "mock-crm", "K-1001"],
        ["get-article", "--system", "mock-erp", "A-3001"],
        ["get-document", "--system", "mock-accounting", "D-6001"],
        ["get-ticket", "--system", "mock-tickets", "T-5001"],
    ):
        while cli.main(argv) != 0:
            assert time.monotonic() < deadline, f"pipeline not active: {argv}"
            time.sleep(1)


@pytest.mark.anyio
async def test_connector_reads_all_mock_systems() -> None:
    async with open_reader(Settings()) as connector:
        contact = await connector.get_contact("mock-crm", "K-1001")
        assert (contact.name, contact.type) == ("Musterbau Ahornweg GmbH", "customer")
        found = await connector.search_contacts("mock-crm", "ahornweg")
        assert [item.external_id for item in found] == ["K-1001"]
        assert (await connector.get_article("mock-erp", "A-3001")).price == Decimal("4.90")
        order = await connector.get_document("mock-erp", "PO-4001")
        invoice = await connector.get_document("mock-accounting", "D-6001")
        assert (order.type, invoice.reference) == ("purchase_order", order.number)
        assert invoice.gross_total == Decimal("2653.70")


@pytest.mark.anyio
async def test_connector_errors() -> None:
    async with open_reader(Settings()) as reader:
        with pytest.raises(NotFoundError):
            await reader.get_contact("mock-crm", "K-9999")
        with pytest.raises(InvalidRequestError):
            await reader.get_contact("mock-crm", "../contacts")
    async with open_writer(Settings()) as writer:
        # There is no write pipeline for the CRM: nothing was executed.
        assert not await writer.is_ready("mock-crm")
        with pytest.raises(WriteNotExecutedError):
            await writer.create_ticket("mock-crm", TicketDraft(subject="Testticket"))


@pytest.mark.anyio
async def test_connector_writes_tickets() -> None:
    async with open_writer(Settings()) as writer, open_reader(Settings()) as reader:
        assert await writer.is_ready("mock-tickets")
        created = await writer.create_ticket(
            "mock-tickets", TicketDraft(subject="Testticket", contact_id="K-1001")
        )
        ticket_id = created.external_id
        await writer.comment_ticket("mock-tickets", ticket_id, "Hallo")
        await writer.update_ticket("mock-tickets", ticket_id, TicketUpdate(status="closed"))
        ticket = await reader.get_ticket("mock-tickets", ticket_id)
        assert (ticket.status, ticket.contact_id) == ("closed", "K-1001")
        assert [comment.text for comment in ticket.comments] == ["Hallo"]


@pytest.mark.parametrize("confirm", [[], ["--confirm"]])
def test_cli_cannot_create_a_ticket(confirm: list[str]) -> None:
    argv = ["create-ticket", "--system", "mock-tickets", "--subject", "CLI-Testticket"]
    with pytest.raises(SystemExit) as exit_info:
        cli.main([*argv, *confirm])
    assert exit_info.value.code == 2
