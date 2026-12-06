"""Acceptance of milestone 3: an approval survives two hard restarts of the API.

Usage: python -m tests.restart.phases <prepare|pending|approve|verify>, with E2E_RUN_ID set to 32
hexadecimal digits. The caller kills and starts the containers in between (CLAUDE.md). No phase
stores anything outside the databases: the run ID finds the users, the case and the ticket.

Every phase must run with --no-deps. Otherwise, Compose resets the mock data, which could hide a
second ticket.
"""

import os
import re
import sys
import time
from collections.abc import Callable
from typing import Any, Final

import httpx2
from sqlalchemy import create_engine, text

from app.core.db import database_url
from app.core.settings import Settings
from tests.e2e.support import TestUser, run_cli, ticket_numbers

N8N_URL: Final = os.environ.get("E2E_N8N_INTERNAL_URL", "http://n8n:5678")
WAIT_SECONDS: Final = 120
PHASES: Final = ("prepare", "pending", "approve", "verify")
EXPECTED_EVENTS: Final = [
    "case.created",
    "model.called",
    "approval.requested",
    "case.waiting",
    "approval.decided",
    "execution.started",
    "execution.executed",
    "case.completed",
]


def _check(condition: object, message: str) -> None:
    """Not `assert`: these checks must also run with python -O."""
    if not condition:
        raise SystemExit(f"FAILED: {message}")


def _wait(condition: Callable[[], bool], message: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not condition():
        _check(time.monotonic() < deadline, message)
        time.sleep(0.5)


class Run:
    """One acceptance run; every phase signs in with its own temporary user."""

    def __init__(self, run_id: str) -> None:
        self.marker = run_id

    def user(self, phase: str) -> TestUser:
        user = TestUser(f"restart-{self.marker}-{phase}@beispiel.test")
        user.create_and_sign_in()
        return user

    def find_case(self, user: TestUser) -> dict[str, Any]:
        # Each phase signs in as someone else, who sees the case without its request text
        # (decision 0048); the proposed ticket of its approval carries the marker.
        approvals = user.get("/api/approvals?scope=all")
        marker = self.marker
        found = [a["case_id"] for a in approvals if marker in a["proposed_args"].get("subject", "")]
        _check(len(found) == 1, f"expected one case, found {len(found)}")
        case: dict[str, Any] = user.get(f"/api/cases/{found[0]}")
        return case

    def check_not_written(self, case: dict[str, Any], status: str) -> None:
        (approval,) = case["approvals"]
        _check(case["status"] == "waiting", f"case is {case['status']}")
        _check(approval["status"] == status, f"approval is {approval['status']}")
        _check(approval["execution"] is None, "there is already an execution")
        _check(ticket_numbers(self.marker) == [], "there is already a ticket")

    def prepare(self) -> None:
        user = self.user("prepare")
        case_id = user.request_ticket(self.marker)
        user.wait_for(case_id, "waiting")
        self.check_not_written(self.find_case(user), "pending")

    def pending(self) -> None:
        self.check_not_written(self.find_case(self.user("pending")), "pending")

    def approve(self) -> None:
        try:
            httpx2.get(f"{N8N_URL}/healthz", timeout=5)
        except httpx2.TransportError:
            pass
        else:
            _check(False, "n8n must be stopped before this phase")
        user = self.user("approve")
        approved = user.approve(self.find_case(user))
        _check(approved["status"] == "approved", "the approval was not stored")
        workflow_id = f"execute:{approved['id']}"
        _wait(lambda: _is_pending(workflow_id), "the workflow did not start")
        self.check_not_written(self.find_case(user), "approved")

    def verify(self) -> None:
        user = self.user("verify")

        def completed() -> bool:
            return bool(self.find_case(user)["status"] == "completed")

        _wait(completed, "the case was not completed")
        tickets: list[str] = []
        for _ in range(2):
            case = self.find_case(user)
            (approval,) = case["approvals"]
            execution = approval["execution"]
            _check(execution["outcome"] == "executed", f"outcome is {execution['outcome']}")
            tickets = ticket_numbers(self.marker)
            _check(tickets == [execution["external_id"]], f"tickets in the mock: {tickets}")
            kinds = [event["kind"] for event in case["events"]]
            _check(kinds == EXPECTED_EVENTS, f"history: {kinds}")
            # Longer than the interval of the dispatcher: nothing may be written again.
            time.sleep(8)
        sys.stdout.write(f"ticket {tickets[0]} exists exactly once, history is complete\n")
        for phase in PHASES:
            email = f"restart-{self.marker}-{phase}@beispiel.test"
            run_cli("app.privacy.cli", "delete-person", "--email", email, "--yes")


def _is_pending(workflow_id: str) -> bool:
    settings = Settings()
    engine = create_engine(database_url(settings, database=settings.workflow_db_name))
    try:
        with engine.connect() as connection:
            query = text("SELECT status FROM dbos.workflow_status WHERE workflow_uuid = :id")
            return bool(connection.execute(query, {"id": workflow_id}).scalar() == "PENDING")
    finally:
        engine.dispose()


def main() -> int:
    phase, run_id = sys.argv[1], os.environ.get("E2E_RUN_ID", "")
    _check(phase in PHASES, f"unknown phase: {phase}")
    _check(re.fullmatch(r"[0-9a-f]{32}", run_id), "E2E_RUN_ID must be 32 hexadecimal digits")
    run = Run(run_id)
    phases = {
        "prepare": run.prepare,
        "pending": run.pending,
        "approve": run.approve,
        "verify": run.verify,
    }
    phases[phase]()
    sys.stdout.write(f"restart-{phase}: passed\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
