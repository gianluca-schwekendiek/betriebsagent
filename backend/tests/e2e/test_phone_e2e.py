"""Calls over sipgate Flow, simulated (decision 0038): Caddy, the listener of the phone tunnel,
API, DBOS, n8n and the mock ticket system. No real call, no tunnel.

The stack uses the scripted model and no transfer number, so a handover ends the call politely.
The webhook token of the stack is used; if none is set, the tests set one and remove it again.
"""

import os
import secrets
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from sqlalchemy import create_engine, select

from app.channels.phone import AFTER_CONSENT, NO_CONSENT, NO_TRANSFER
from app.channels.speech import ANSWERED
from app.core.settings import Settings
from mock_systems.config import MockSettings
from mock_systems.models import SupportTicket
from tests.e2e.support import TestUser, https_client, run_cli, tables_containing

TOKEN_FILE = Path("/run/sipgate-secrets/sipgate_webhook_token")
APP_UID = 10001  # user "app" in backend/Dockerfile
# The e2e container shares Caddy's network namespace, like the tunnel.
LISTENER = "http://127.0.0.1:8081"
PATH = "/api/phone/sipgate"
# The knowledge sync starts with the API; give it time before a question counts as unanswered.
SYNC_SECONDS = 60


@pytest.fixture(scope="module")
def token() -> Iterator[str]:
    if TOKEN_FILE.exists():
        yield TOKEN_FILE.read_text(encoding="utf-8").strip()
        return
    value = secrets.token_urlsafe(32)
    descriptor = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(value + "\n")
    os.chown(TOKEN_FILE, APP_UID, APP_UID)
    try:
        yield value
    finally:
        TOKEN_FILE.unlink(missing_ok=True)


class Caller:
    """One simulated call with a made-up number."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.http = https_client()
        self.session_id = str(uuid.uuid4())
        self.number = "4915" + "".join(secrets.choice("0123456789") for _ in range(9))

    def send(self, kind: str, **fields: object) -> list[dict[str, Any]]:
        session: dict[str, str] = {"id": self.session_id, "account_id": "e2e"}
        if kind == "session_start":
            session |= {"direction": "inbound", "from_phone_number": self.number}
        response = self.http.post(
            PATH,
            json={"type": kind, "session": session, **fields},
            headers={"X-API-TOKEN": self.token},
        )
        response.raise_for_status()
        return [] if response.status_code == 204 else list(response.json())

    def spoken(self, kind: str, **fields: object) -> list[str]:
        return [a["text"] for a in self.send(kind, **fields) if a["type"] == "speak"]

    def agree(self) -> None:
        announcement = self.spoken("session_start")
        assert len(announcement) == 1
        assert "KI-Assistenten" in announcement[0]
        assert self.spoken("user_speak", text="Ja") == [AFTER_CONSENT]

    def ask(self, sentence: str) -> list[str]:
        """The answer, waiting through hold lines like sipgate would."""
        spoken = self.spoken("user_speak", text=sentence)
        for _ in range(5):
            if not spoken or not spoken[0].startswith(("Einen Moment", "Ich suche", "Gleich")):
                break
            spoken = self.spoken("assistant_speech_ended")
        return spoken

    def end(self) -> None:
        assert self.send("session_end") == []
        self.http.close()


def _ticket_body(marker: str) -> str:
    engine = create_engine(MockSettings().database_url())
    try:
        with engine.connect() as connection:
            query = select(SupportTicket.body).where(SupportTicket.title.contains(marker))
            body: str = connection.execute(query).scalar_one()
            return body
    finally:
        engine.dispose()


def test_a_caller_agrees_and_gets_an_answer_from_public_knowledge(token: str) -> None:
    deadline = time.monotonic() + SYNC_SECONDS
    while True:
        caller = Caller(token)
        caller.agree()
        spoken = caller.ask("Wie lange dauert die Lieferung?")
        caller.end()
        if (spoken and spoken[0].startswith("Testmodell")) or time.monotonic() > deadline:
            break
        time.sleep(2)
    (answer,) = spoken
    assert answer.startswith("Testmodell")
    assert "[Q1]" not in answer
    assert "Quelle: " in answer
    # The number is stored nowhere in plain text, also not by the workflow engine.
    settings = Settings()
    for database in (settings.db_name, settings.workflow_db_name):
        assert tables_containing(database, caller.number) == []


def test_internal_knowledge_is_not_read_to_callers(token: str, support: TestUser) -> None:
    """Skonto is only in the finance area (finanzen/zahlungsbedingungen-intern.md), where
    accounting finds it. A caller's search has public rights only: the agent cites public
    documents or hands over. The test model answers from any hit, so the sources count."""
    marker = uuid.uuid4().hex
    caller = Caller(token)
    caller.agree()
    spoken = caller.ask(f"Wie viel Skonto gibt es {marker}?")
    caller.end()
    assert "zahlungsbedingungen" not in " ".join(spoken).lower()
    (case,) = [
        c for c in support.get("/api/cases") if c["task"] == "phone" and marker in c["title"]
    ]
    detail = support.get(f"/api/cases/{case['id']}")
    folders = {source["external_id"].split("/")[0] for source in detail["answer_sources"]}
    assert folders <= {"oeffentlich"}, folders


def test_without_consent_nothing_is_stored(token: str) -> None:
    caller = Caller(token)
    caller.send("session_start")
    assert caller.spoken("user_speak", text="Nein") == [f"{NO_CONSENT} {NO_TRANSFER}"]
    assert caller.send("assistant_speech_ended") == [
        {"type": "hangup", "session_id": caller.session_id}
    ]
    caller.end()
    assert tables_containing(Settings().db_name, f"sipgate:{caller.session_id}") == []


def test_the_webhook_needs_its_token(token: str) -> None:
    with https_client() as http:
        event = {"type": "session_start", "session": {"id": str(uuid.uuid4())}}
        assert http.post(PATH, json=event).status_code == 401
        assert http.post(PATH, json=event, headers={"X-API-TOKEN": token + "x"}).status_code == 401


def test_the_tunnel_listener_passes_only_the_webhook(token: str) -> None:
    with httpx2.Client(base_url=LISTENER, timeout=30) as http:
        event = {"type": "session_end", "session": {"id": str(uuid.uuid4())}}
        assert http.post(PATH, json=event).status_code == 401
        assert http.post(PATH, json=event, headers={"X-API-TOKEN": token}).status_code == 204
        login = {"email": "x@beispiel.test", "password": "x"}
        assert http.post("/api/auth/login", json=login).status_code == 404
        assert http.get("/api/health/live").status_code == 404
        assert http.get("/").status_code == 404
        assert http.get("/api/phone/../auth/session").status_code == 404
        large = {"type": "user_speak", "text": "x" * 70_000, "session": {"id": "x"}}
        assert http.post(PATH, json=large, headers={"X-API-TOKEN": token}).status_code == 413


def test_a_caller_is_erased_by_number(token: str) -> None:
    caller = Caller(token)
    caller.agree()
    caller.ask(f"Bitte notieren: Rückruf gewünscht {uuid.uuid4().hex}")
    caller.end()
    assert tables_containing(Settings().db_name, f"sipgate:{caller.session_id}") != []
    run_cli("app.privacy.cli", "delete-person", "--phone", f"+{caller.number}", "--yes")
    assert tables_containing(Settings().db_name, f"sipgate:{caller.session_id}") == []
    assert tables_containing(Settings().db_name, caller.session_id) == []


@pytest.fixture
def support() -> Iterator[TestUser]:
    user = TestUser()
    user.create_and_sign_in()
    yield user
    user.http.close()
    run_cli("app.privacy.cli", "delete-person", "--email", user.email, "--yes")


def test_a_concern_from_the_phone_becomes_one_ticket_after_approval(
    token: str, support: TestUser
) -> None:
    marker = uuid.uuid4().hex
    caller = Caller(token)
    caller.agree()
    assert caller.ask(f"Der Karton kam beschädigt an {marker}") == [ANSWERED]
    caller.end()
    cases = [c for c in support.get("/api/cases") if c["task"] == "phone" and marker in c["title"]]
    (case,) = cases
    assert case["requested_by"] == "Anrufer (Telefon)"
    detail = support.wait_for(case["id"], "waiting")
    (approval,) = detail["approvals"]
    assert approval["proposed_args"]["contact_id"] is None
    support.approve(detail)
    support.wait_for(case["id"], "completed")
    assert f"Eingang: Telefon · Vorgang {case['id']}" in _ticket_body(marker)
