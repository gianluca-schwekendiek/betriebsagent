"""Acceptance of milestone 9: a restore from the backup into a fresh environment (decision 0043).

Usage: python -m tests.backup_acceptance.phases <prepare|approve|verify>, with E2E_RUN_ID set to
32 hexadecimal digits, in the e2e service with --no-deps. The caller runs between the phases:
after prepare, n8n stops; after approve, the backup runs, the volumes of the application are
removed, and the restore and the start follow (CLAUDE.md, .github/workflows/ci.yml).

Three cases carry the run ID in their title:
- done: approved and executed before the backup; afterwards its ticket exists exactly once.
- open: waiting for a decision in the backup; the restore cancels it.
- approved: approved while n8n was down, so the backup has no execution; the restore sends it to
  clarification, and nothing is ever written for it.
A fourth case after the restore proves that n8n can still decrypt its credentials.
"""

import os
import re
import sys
import time
from collections.abc import Callable
from typing import Any, Final

from tests.e2e.support import TestUser, run_cli, ticket_numbers

WAIT_SECONDS: Final = 120
PHASES: Final = ("prepare", "approve", "verify")


def _check(condition: object, message: str) -> None:
    if not condition:
        sys.stderr.write(f"FAILED: {message}\n")
        sys.exit(1)


def _wait(condition: Callable[[], bool], message: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(1)
    _check(False, message)


class Run:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id

    def marker(self, name: str) -> str:
        return f"{self.run_id}-{name}"

    def user(self, phase: str) -> TestUser:
        user = TestUser(f"backup-{self.run_id}-{phase}@beispiel.test")
        user.create_and_sign_in()
        return user

    def case(self, user: TestUser, name: str) -> dict[str, Any]:
        # Each phase signs in as someone else, who sees the case without its request text
        # (decision 0048); the proposed ticket of its approval carries the marker.
        marker = self.marker(name)
        approvals = user.get("/api/approvals?scope=all")
        found = [a["case_id"] for a in approvals if marker in a["proposed_args"].get("subject", "")]
        _check(len(found) == 1, f"{name}: expected one case, found {len(found)}")
        case: dict[str, Any] = user.get(f"/api/cases/{found[0]}")
        return case

    def prepare(self) -> None:
        user = self.user("prepare")
        done = user.request_ticket(self.marker("done"))
        user.approve(user.wait_for(done, "waiting"))
        user.wait_for(done, "completed")
        for name in ("open", "approved"):
            user.wait_for(user.request_ticket(self.marker(name)), "waiting")
        _check(len(ticket_numbers(self.marker("done"))) == 1, "done: no ticket")

    def approve(self) -> None:
        user = self.user("approve")
        approved = user.approve(self.case(user, "approved"))
        _check(approved["status"] == "approved", "approved: the decision was not stored")
        # n8n is down: the workflow waits before it reserves the execution.
        time.sleep(3)
        (approval,) = self.case(user, "approved")["approvals"]
        _check(approval["execution"] is None, "approved: there is already an execution")

    def verify(self) -> None:
        user = self.user("verify")

        done = self.case(user, "done")
        (approval,) = done["approvals"]
        _check(done["status"] == "completed", f"done: case is {done['status']}")
        _check(approval["execution"]["outcome"] == "executed", "done: not executed")
        tickets = ticket_numbers(self.marker("done"))
        _check(tickets == [approval["execution"]["external_id"]], f"done: tickets {tickets}")
        kinds = [event["kind"] for event in done["events"]]
        _check(kinds[-1] == "case.completed", f"done: history {kinds}")

        def settled(name: str) -> bool:
            return bool(self.case(user, name)["status"] != "waiting")

        _wait(lambda: settled("open"), "open: the case still waits")
        (approval,) = self.case(user, "open")["approvals"]
        _check(approval["status"] == "cancelled", f"open: approval is {approval['status']}")

        _wait(lambda: settled("approved"), "approved: the case still waits")
        (approval,) = self.case(user, "approved")["approvals"]
        execution = approval["execution"]
        _check(execution["outcome"] == "unknown", f"approved: outcome {execution['outcome']}")
        _check(execution["outcome_code"] == "restored", "approved: not marked as restored")
        # Longer than the interval of the dispatcher: nothing may be written for it.
        time.sleep(8)
        _check(ticket_numbers(self.marker("approved")) == [], "approved: a ticket was written")
        # A person clarifies it as usual; until then, the case cannot be deleted.
        resolution = {"resolution": "not_executed", "reason": "Nach Wiederherstellung geprüft"}
        resolved = user.post(f"/api/approvals/{approval['id']}/resolution", resolution)
        _check(resolved["execution"]["resolution"] == "not_executed", "approved: not clarified")

        after = user.request_ticket(self.marker("after"))
        user.approve(user.wait_for(after, "waiting"))
        user.wait_for(after, "completed")
        _check(len(ticket_numbers(self.marker("after"))) == 1, "after: n8n wrote no ticket")
        sys.stdout.write("restore verified: history, open approvals and n8n are as expected\n")
        for phase in PHASES:
            email = f"backup-{self.run_id}-{phase}@beispiel.test"
            run_cli("app.privacy.cli", "delete-person", "--email", email, "--yes")


def main(argv: list[str]) -> int:
    run_id = os.environ.get("E2E_RUN_ID", "")
    if len(argv) != 2 or argv[1] not in PHASES or not re.fullmatch(r"[0-9a-f]{32}", run_id):
        sys.stderr.write(f"usage: E2E_RUN_ID=<32 hex digits> {argv[0]} <{'|'.join(PHASES)}>\n")
        return 2
    getattr(Run(run_id), argv[1])()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
