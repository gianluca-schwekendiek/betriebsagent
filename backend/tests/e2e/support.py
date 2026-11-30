"""Shared helpers: a temporary user with a browser-like session, and a look into the mocks."""

import os
import secrets
import ssl
import subprocess
import sys
import time
import uuid
from typing import Any

import httpx2
import pyotp
from sqlalchemy import create_engine, inspect, select, text

from app.core.db import database_url
from app.core.settings import Settings
from mock_systems.config import MockSettings
from mock_systems.models import SupportTicket

BASE_URL = os.environ.get("E2E_BASE_URL", "https://localhost:8443")
CA_FILE = os.environ.get("E2E_CA_FILE", "")
STATUS_TIMEOUT_SECONDS = 60


def run_cli(module: str, *args: str, stdin: str | None = None) -> None:
    command = [sys.executable, "-m", module, *args]
    subprocess.run(command, input=stdin, text=True, check=True, capture_output=True)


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


def tables_containing(database: str, value: str) -> list[str]:
    """Tables in any schema of an application database with this text anywhere in a row."""
    engine = create_engine(database_url(Settings(), database=database))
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

    def create_and_sign_in(self) -> None:
        password = secrets.token_urlsafe(18)
        arguments = ["--email", self.email, "--name", "E2E-Testnutzer", "--role", "employee"]
        arguments += ["--area", "support", "--password-stdin"]
        run_cli("app.auth.cli", "create-user", *arguments, stdin=password)
        self.sign_in(password)

    def sign_in(self, password: str) -> None:
        """Sign in for the first time, which sets up the second factor."""
        credentials = {"email": self.email, "password": password}
        self.http.post("/api/auth/login", json=credentials).raise_for_status()
        setup = self.post("/api/auth/totp/setup", {})
        self.post("/api/auth/totp/confirm", {"code": pyotp.TOTP(setup["secret"]).now()})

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
