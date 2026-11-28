"""Connector end to end: connector -> n8n -> mock systems (acceptance of milestone 2)."""

import json
import time
from decimal import Decimal

import pytest

from app.connectors import cli
from app.connectors.interface import (
    InvalidRequestError,
    NotFoundError,
    PipelineError,
    TicketDraft,
    TicketUpdate,
    open_connector,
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
    async with open_connector(Settings()) as connector:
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
    async with open_connector(Settings()) as connector:
        with pytest.raises(NotFoundError):
            await connector.get_contact("mock-crm", "K-9999")
        with pytest.raises(InvalidRequestError):
            await connector.get_contact("mock-crm", "../contacts")
        # There is no write pipeline for the CRM: nothing was executed.
        with pytest.raises(PipelineError) as error:
            await connector.create_ticket("mock-crm", TicketDraft(subject="Testticket"))
        assert error.type is PipelineError


@pytest.mark.anyio
async def test_connector_writes_tickets() -> None:
    async with open_connector(Settings()) as connector:
        created = await connector.create_ticket(
            "mock-tickets", TicketDraft(subject="Testticket", contact_id="K-1001")
        )
        ticket_id = created.external_id
        await connector.comment_ticket("mock-tickets", ticket_id, "Hallo")
        await connector.update_ticket("mock-tickets", ticket_id, TicketUpdate(status="closed"))
        ticket = await connector.get_ticket("mock-tickets", ticket_id)
        assert (ticket.status, ticket.contact_id) == ("closed", "K-1001")
        assert [comment.text for comment in ticket.comments] == ["Hallo"]


def test_cli_creates_a_ticket_only_with_confirm(capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["create-ticket", "--system", "mock-tickets", "--subject", "CLI-Testticket"]
    assert cli.main(argv) == 2
    assert json.loads(capsys.readouterr().out)["change"]["subject"] == "CLI-Testticket"

    assert cli.main([*argv, "--confirm"]) == 0
    ticket_id = json.loads(capsys.readouterr().out)["external_id"]
    assert cli.main(["get-ticket", "--system", "mock-tickets", ticket_id]) == 0
    assert json.loads(capsys.readouterr().out)["subject"] == "CLI-Testticket"
