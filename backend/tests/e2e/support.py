"""Shared helpers: a temporary user with a browser-like session, and a look into the mocks."""

import os
import secrets
import ssl
import subprocess
import sys
import time
import uuid
from dataclasses import replace
from typing import Any

import httpx2
import pyotp
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.core.db import owner_database_url
from app.core.settings import Settings
from mock_systems.config import MockSettings
from mock_systems.models import (
    ErpPurchaseOrder,
    ErpPurchaseOrderLine,
    SupportTicket,
    TicketComment,
)
from tests.invoice_samples import Invoice

BASE_URL = os.environ.get("E2E_BASE_URL", "https://localhost:8443")
CA_FILE = os.environ.get("E2E_CA_FILE", "")
STATUS_TIMEOUT_SECONDS = 60
# The only ticket system and the only mailbox the tests may write to.
MOCK_TICKETS = "mock-tickets"
MOCK_MAIL = "mock-mail"


def run_cli(module: str, *args: str, stdin: str | None = None) -> str:
    command = [sys.executable, "-m", module, *args]
    done = subprocess.run(command, input=stdin, text=True, check=True, capture_output=True)
    return done.stdout


def setup_code_from(output: str) -> str:
    """The one-time code that create-user, reset-second-factor and setup-code print."""
    (line,) = [line for line in output.splitlines() if line.startswith("setup code")]
    return line.rsplit(" ", 1)[-1]


def https_client() -> httpx2.Client:
    return httpx2.Client(
        base_url=BASE_URL,
        verify=ssl.create_default_context(cafile=CA_FILE),
        headers={"Origin": BASE_URL},
        timeout=30,
    )


def ticket_numbers(marker: str) -> list[str]:
    """Tickets with this marker, read directly from the database of the mock ticket system."""
    engine = create_engine(MockSettings().database_url())
    try:
        with engine.connect() as connection:
            query = select(SupportTicket.ticket_no).where(SupportTicket.title.contains(marker))
            return list(connection.execute(query).scalars())
    finally:
        engine.dispose()


def ticket_row(ticket_no: str) -> tuple[str, str | None]:
    """State and assignee of a ticket, read directly from the mock ticket system."""
    engine = create_engine(MockSettings().database_url())
    try:
        with engine.connect() as connection:
            query = select(SupportTicket.state, SupportTicket.assignee).where(
                SupportTicket.ticket_no == ticket_no
            )
            state, assignee = connection.execute(query).one()
            return state, assignee
    finally:
        engine.dispose()


def comment_authors(ticket_no: str, marker: str) -> list[str]:
    """Authors of the comments of a ticket that contain the marker."""
    engine = create_engine(MockSettings().database_url())
    try:
        with engine.connect() as connection:
            query = select(TicketComment.author).where(
                TicketComment.ticket_no == ticket_no, TicketComment.body.contains(marker)
            )
            return list(connection.execute(query).scalars())
    finally:
        engine.dispose()


def own_order(invoice: Invoice, number: str) -> Invoice:
    """The invoice with this number for an order of its own, a copy of the seed order in the mock
    ERP. All invoices for one order count together (decision 0037), so tests that expect a
    booking never share an order."""
    order_no = f"E2E-{uuid.uuid4().hex[:8].upper()}"
    engine = create_engine(MockSettings().database_url())
    try:
        with Session(engine) as session, session.begin():
            seed = session.get_one(ErpPurchaseOrder, invoice.order)
            session.add(
                ErpPurchaseOrder(
                    po_number=order_no,
                    supplier_no=seed.supplier_no,
                    order_date=seed.order_date,
                    order_state=seed.order_state,
                    currency=seed.currency,
                    lines=[
                        ErpPurchaseOrderLine(
                            line_no=line.line_no,
                            sku=line.sku,
                            quantity=line.quantity,
                            purchase_price=line.purchase_price,
                        )
                        for line in seed.lines
                    ],
                )
            )
    finally:
        engine.dispose()
    return replace(invoice, number=number, order=order_no)


def tables_containing(database: str, value: str) -> list[str]:
    """Tables in any schema of an application database with this text anywhere in a row. As the
    owner, who reads every table; the API's role may not (milestone 9)."""
    engine = create_engine(owner_database_url(Settings(), database=database))
    found: list[str] = []
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            for schema in inspector.get_schema_names():
                if schema == "information_schema":
                    continue
                for table in inspector.get_table_names(schema=schema):
                    name = f'"{schema}"."{table}"'
                    query = text(
                        f"SELECT count(*) FROM {name} AS t"  # noqa: S608
                        " WHERE position(CAST(:value AS text) IN CAST(t AS text)) > 0"
                    )
                    if connection.execute(query, {"value": value}).scalar_one() > 0:
                        found.append(name)
    finally:
        engine.dispose()
    return found


class TestUser:
    """A support employee that exists only for one test run."""

    __test__ = False

    def __init__(self, email: str | None = None) -> None:
        self.email = email or f"e2e-{uuid.uuid4().hex}@beispiel.test"
        self.http = https_client()

    def create_and_sign_in(self, role: str = "employee", area: str = "support") -> None:
        password = secrets.token_urlsafe(18)
        arguments = ["--email", self.email, "--name", "E2E-Testnutzer", "--role", role]
        arguments += ["--area", area, "--password-stdin"]
        output = run_cli("app.auth.cli", "create-user", *arguments, stdin=password)
        self.sign_in(password, setup_code_from(output))

    def sign_in(self, password: str, setup_code: str) -> None:
        """Sign in for the first time, which sets up the second factor.

        Stops before any request if the API writes to another ticket system or mailbox than the
        mock: an admin may have changed it in the interface, and the tests would create real
        tickets (decision 0046) or send real mails (decision 0060). The Gmail and IMAP tests
        switch the mailbox only after their users signed in, and back at the end.
        """
        credentials = {"email": self.email, "password": password}
        self.http.post("/api/auth/login", json=credentials).raise_for_status()
        setup = self.post("/api/auth/totp/setup", {"setup_code": setup_code})
        self.post("/api/auth/totp/confirm", {"code": pyotp.TOTP(setup["secret"]).now()})
        options = self.get("/api/ticket-options")
        system = options["ticket_system"]
        if system != MOCK_TICKETS:
            msg = f"the API writes to {system}; the tests need {MOCK_TICKETS} (settings page)"
            raise RuntimeError(msg)
        mailbox = options["mail_system"]
        if mailbox != MOCK_MAIL:
            msg = f"the mailbox is {mailbox}; the tests need {MOCK_MAIL} (settings page)"
            raise RuntimeError(msg)

    def get(self, path: str) -> Any:
        response = self.http.get(path)
        response.raise_for_status()
        return response.json()

    def post(self, path: str, body: object) -> Any:
        csrf = self.get("/api/auth/session")["csrf_token"]
        response = self.http.post(path, json=body, headers={"X-CSRF-Token": csrf})
        response.raise_for_status()
        return response.json()

    def request_ticket(self, marker: str) -> str:
        """Start a run of the scripted model; it proposes a ticket with this subject."""
        body = {"request_id": str(uuid.uuid4()), "text": f"E2E-Ticket {marker}"}
        case_id: str = self.post("/api/cases", body)["id"]
        return case_id

    def wait_for(self, case_id: str, status: str) -> dict[str, Any]:
        deadline = time.monotonic() + STATUS_TIMEOUT_SECONDS
        while True:
            case: dict[str, Any] = self.get(f"/api/cases/{case_id}")
            if case["status"] == status:
                return case
            assert time.monotonic() < deadline, f"case is {case['status']}, not {status}"
            time.sleep(0.5)

    def approve(self, case: dict[str, Any]) -> dict[str, Any]:
        (approval,) = case["approvals"]
        decision = {"kind": "approve", "fingerprint": approval["fingerprint"]}
        decided: dict[str, Any] = self.post(f"/api/approvals/{approval['id']}/decision", decision)
        return decided

    # ----- chat -----------------------------------------------------------------------

    def start_chat(self, message: str) -> dict[str, Any]:
        body = {"request_id": str(uuid.uuid4()), "text": message}
        conversation: dict[str, Any] = self.post("/api/conversations", body)
        return conversation

    def send(self, conversation_id: str, message: str) -> dict[str, Any]:
        body = {"request_id": str(uuid.uuid4()), "text": message}
        path = f"/api/conversations/{conversation_id}/messages"
        conversation: dict[str, Any] = self.post(path, body)
        return conversation

    def wait_for_reply(self, conversation_id: str, after: int) -> dict[str, Any]:
        """The next message of the agent once there are more than `after` messages."""
        deadline = time.monotonic() + STATUS_TIMEOUT_SECONDS
        while True:
            conversation: dict[str, Any] = self.get(f"/api/conversations/{conversation_id}")
            messages = conversation["messages"]
            if len(messages) > after and messages[-1]["role"] == "agent":
                reply: dict[str, Any] = messages[-1]
                return reply
            assert time.monotonic() < deadline, f"no reply after {len(messages)} messages"
            time.sleep(0.5)

    def decide_approval(self, approval_id: str, kind: str = "approve") -> dict[str, Any]:
        approval = self.get(f"/api/approvals/{approval_id}")
        decision = {"kind": kind, "fingerprint": approval["fingerprint"]}
        decided: dict[str, Any] = self.post(f"/api/approvals/{approval_id}/decision", decision)
        return decided
