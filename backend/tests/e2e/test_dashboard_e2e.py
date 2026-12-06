"""Dashboard through Caddy (decision 0040): overview, sources, pipelines and the live connection."""

import json
import ssl
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import ClientConnection, connect

from tests.e2e.support import BASE_URL, CA_FILE, TestUser, run_cli

SESSION_COOKIE = "__Host-ba_session"
LIVE_URL = BASE_URL.replace("https://", "wss://", 1) + "/api/live"
WAIT_SECONDS = 30


@pytest.fixture
def management() -> Iterator[TestUser]:
    user = TestUser()
    user.create_and_sign_in("management", "support")
    yield user
    user.http.close()


@contextmanager
def _live(cookie: str | None, origin: str = BASE_URL) -> Iterator[ClientConnection]:
    headers = {"Origin": origin}
    if cookie is not None:
        headers["Cookie"] = f"{SESSION_COOKIE}={cookie}"
    context = ssl.create_default_context(cafile=CA_FILE)
    with connect(LIVE_URL, ssl=context, additional_headers=headers, open_timeout=10) as socket:
        yield socket


def _cookie(user: TestUser) -> str:
    cookie = user.http.cookies.get(SESSION_COOKIE)
    assert cookie is not None
    return cookie


def _until(read: Any, check: Any) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        value = read()
        if check(value):
            return value
        assert time.monotonic() < deadline, f"not reached: {value!r}"
        time.sleep(1)


def test_a_new_case_reaches_an_open_page_over_the_live_connection(management: TestUser) -> None:
    with _live(_cookie(management)) as socket:
        management.request_ticket(f"live-{uuid.uuid4().hex}")
        message = json.loads(socket.recv(timeout=WAIT_SECONDS))
    assert message == {"type": "changed"}


@pytest.mark.parametrize("case", ["no session", "foreign origin", "unknown session"])
def test_the_live_connection_needs_a_session_and_the_own_origin(
    management: TestUser, case: str
) -> None:
    cookie: str | None = _cookie(management)
    origin = BASE_URL
    if case == "no session":
        cookie = None
    elif case == "foreign origin":
        origin = "https://evil.example"
    else:
        cookie = "unbekannt"
    with pytest.raises(InvalidStatus) as refused, _live(cookie, origin):
        pass
    assert refused.value.response.status_code == 403


def test_the_overview_and_the_pages_for_management_through_caddy(management: TestUser) -> None:
    case_id = management.request_ticket(f"overview-{uuid.uuid4().hex}")
    management.wait_for(case_id, "waiting")
    overview = management.get("/api/overview")
    assert any(c["task"] == "support" and c["count"] >= 1 for c in overview["cases"])
    assert overview["open_approvals"] >= 1
    assert overview["costs"]["mode"] == "scripted"

    sources = management.get("/api/knowledge/status")
    assert {"files", "tickets"} <= {s["source"] for s in sources}
    # The proposal read the mock systems; the mailbox is read every few seconds.
    pipelines = _until(lambda: management.get("/api/pipelines"), lambda found: len(found) > 0)
    assert all(p["direction"] in {"read", "write"} for p in pipelines)
    assert all("subject" not in json.dumps(p) for p in pipelines)


def test_employees_get_no_sources_and_no_pipelines() -> None:
    user = TestUser()
    user.create_and_sign_in()
    try:
        for path in ("/api/knowledge/status", "/api/pipelines"):
            assert user.http.get(path).status_code == 403
        assert user.get("/api/overview")["costs"] is None
    finally:
        user.http.close()


def test_a_scripted_benchmark_run_reaches_the_dashboard(management: TestUser) -> None:
    run_cli("app.benchmark.cli", "run", "--set", "all", "--models", "scripted")
    runs = [r for r in management.get("/api/benchmark/runs") if r["model"] == "scripted"]
    newest: dict[str, dict[str, Any]] = {}
    for run in runs:
        newest.setdefault(run["test_set"], run)
    assert set(newest) == {"wissen", "werkzeuge", "rechnungen", "telefon"}
    assert all(run["status"] == "completed" for run in newest.values())
    assert newest["werkzeuge"]["tool_success_pct"] is not None
    detail = management.get(f"/api/benchmark/runs/{newest['wissen']['id']}")
    assert len(detail["results"]) == detail["cases_total"] == 53
