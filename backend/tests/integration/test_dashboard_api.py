"""Dashboard through the HTTP API: overview by area, knowledge sources and pipelines."""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx2
import pyotp
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from app.api.interface import create_app
from app.audit.interface import AuditService, NewEvent, append_event
from app.auth.service import AuthService
from app.benchmark.interface import BenchmarkStore
from app.connectors.interface import PipelineStatusStore
from app.core.db import Database
from app.core.settings import Settings
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.helpers import ORIGIN, setup_code

pytestmark = pytest.mark.anyio

PASSWORD = "ein-langes-test-passwort"


class User:
    def __init__(self, http: httpx2.AsyncClient, email: str) -> None:
        self.http = http
        self.email = email
        self.csrf: dict[str, str] = {}

    async def sign_in(self, code: str) -> None:
        await self.http.post("/api/auth/login", json={"email": self.email, "password": PASSWORD})
        await self.refresh()
        setup = await self.http.post(
            "/api/auth/totp/setup", json={"setup_code": code}, headers=self.csrf
        )
        code = pyotp.TOTP(setup.json()["secret"]).now()
        await self.http.post("/api/auth/totp/confirm", json={"code": code}, headers=self.csrf)
        await self.refresh()

    async def refresh(self) -> None:
        state = (await self.http.get("/api/auth/session")).json()
        self.csrf = {"X-CSRF-Token": state["csrf_token"]}

    async def get(self, path: str) -> httpx2.Response:
        return await self.http.get(f"/api{path}")


class Api:
    def __init__(self, app: FastAPI, service: AuthService) -> None:
        self.app = app
        self.service = service
        self.clients: list[httpx2.AsyncClient] = []

    async def user(self, role: str = "employee", areas: tuple[str, ...] = ("support",)) -> User:
        email = f"{uuid.uuid4().hex}@beispiel.test"
        await self.service.create_user(email, f"Test {role}", PASSWORD, (role,), areas)
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        )
        self.clients.append(http)
        user = User(http, email)
        await user.sign_in(await setup_code(self.service, email))
        return user


@pytest.fixture
async def api(migrated: Settings, database: Database, service: AuthService) -> AsyncIterator[Api]:
    app = create_app(
        settings=migrated,
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: FakeModel(),
    )
    async with app.router.lifespan_context(app):
        result = Api(app, service)
        yield result
        for client in result.clients:
            await client.aclose()


async def _case(database: Database, area: str, task: str, status: str) -> None:
    closed = status in {"completed", "needs_human"}
    async with database.transaction() as s:
        await s.execute(
            text(
                "INSERT INTO workflows.cases (id, requested_by, area, status, code, task,"
                " request_text, closed_at) VALUES (:id, :user, :area, :status, 'test', :task,"
                " 'Testanfrage', CASE WHEN :closed THEN now() END)"
            ),
            {
                "id": uuid.uuid4(),
                "user": uuid.uuid4(),
                "area": area,
                "status": status,
                "task": task,
                "closed": closed,
            },
        )


async def _event(database: Database, area: str, kind: str, code: str | None) -> None:
    async with database.transaction() as s:
        await append_event(
            s,
            NewEvent(
                id=uuid.uuid4(),
                case_id=uuid.uuid4(),
                area=area,
                kind=kind,
                actor="agent",
                code=code,
            ),
        )


def _code() -> str:
    """Events stay between tests (append-only), so each test looks for its own codes."""
    return f"test_{uuid.uuid4().hex[:12]}"


async def test_the_overview_counts_only_the_areas_of_the_user(api: Api, database: Database) -> None:
    # Statuses the running app leaves alone; "new" cases would be worked on.
    await _case(database, "support", "triage", "completed")
    await _case(database, "support", "triage", "completed")
    await _case(database, "support", "phone", "needs_human")
    await _case(database, "finance", "invoice", "unclear")
    support_error, finance_error = _code(), _code()
    await _event(database, "support", "model.called", support_error)
    await _event(database, "support", "model.called", "ok")
    await _event(database, "finance", "tool.called", finance_error)

    support = (await (await api.user()).get("/overview")).json()
    assert {(c["task"], c["status"], c["count"]) for c in support["cases"]} == {
        ("triage", "completed", 2),
        ("phone", "needs_human", 1),
    }
    codes = {p["code"]: (p["kind"], p["count"]) for p in support["problems"]}
    assert codes[support_error] == ("model.called", 1)
    assert finance_error not in codes
    assert "ok" not in codes
    assert (support["open_approvals"], support["problem_hours"], support["costs"]) == (0, 24, None)

    finance = (await (await api.user("accounting", ("finance",))).get("/overview")).json()
    assert [(c["task"], c["count"]) for c in finance["cases"]] == [("invoice", 1)]
    finance_codes = {p["code"] for p in finance["problems"]}
    assert finance_error in finance_codes
    assert support_error not in finance_codes


async def test_only_problems_of_the_last_hours_count(database: Database) -> None:
    code = _code()
    await _event(database, "support", "execution.unknown", code)
    await _event(database, "support", "tool.called", "not_found")
    audit = AuditService(database)
    found = {(p.kind, p.code) for p in await audit.problems_since(("support",), 24)}
    assert ("execution.unknown", code) in found
    # A missing object is an answer of the system, not a failure.
    assert ("tool.called", "not_found") not in found
    # Written in an earlier transaction, so older than "now" with a window of zero hours.
    assert code not in {p.code for p in await audit.problems_since(("support",), 0)}


async def test_only_management_sees_the_costs_of_the_day(api: Api) -> None:
    costs = (await (await api.user("management")).get("/overview")).json()["costs"]
    assert costs is not None
    assert set(costs) == {"estimated_usd", "limit_usd", "mode"}


@pytest.mark.parametrize("path", ["/knowledge/status", "/pipelines"])
async def test_sources_and_pipelines_are_for_management_only(api: Api, path: str) -> None:
    for role, areas in [("employee", ("support",)), ("accounting", ("finance",))]:
        response = await (await api.user(role, areas)).get(path)
        assert response.status_code == 403
    response = await (await api.user("management", ("support", "finance"))).get(path)
    assert response.status_code == 200


async def test_the_knowledge_status_lists_each_source(api: Api, database: Database) -> None:
    async with database.transaction() as s:
        await s.execute(
            text(
                "INSERT INTO knowledge.sync_state (source, last_run_at, code, last_updated,"
                " last_deleted, last_failed) VALUES ('tickets', now(), NULL, 3, 1, 0)"
            )
        )
    management = await api.user("management", ("support", "finance"))
    (tickets,) = (await management.get("/knowledge/status")).json()
    assert (tickets["source"], tickets["documents"], tickets["updated"], tickets["deleted"]) == (
        "tickets",
        0,
        3,
        1,
    )


# ----- pipeline status ------------------------------------------------------------------


async def test_the_status_keeps_the_last_call_and_counts_failures_of_a_day(
    database: Database,
) -> None:
    store = PipelineStatusStore(database)
    await store.record("mock-tickets", "read", "ok", 12)
    await store.record("mock-tickets", "read", "not_found", 8)
    await store.record("jira", "write", "outcome_unknown", 900)
    await store.record("jira", "write", "not_executed", 40)
    await store.record("jira", "write", "ok", 300)

    (jira, tickets) = await store.list_status()
    assert (tickets.code, tickets.duration_ms, tickets.failures) == ("not_found", 8, 0)
    assert (tickets.last_error_at, tickets.last_ok_at is not None) == (None, True)
    assert (jira.code, jira.failures, jira.last_error_code) == ("ok", 2, "not_executed")
    assert jira.failures_since is not None

    # Failures stay visible while the last one is less than a day old, counted since the first.
    async def move(column: str, days: int) -> None:
        async with database.transaction() as s:
            await s.execute(
                text(
                    f"UPDATE connectors.pipeline_status SET {column} = {column} - :age"  # noqa: S608
                    " WHERE system = 'jira'"
                ),
                {"age": timedelta(days=days)},
            )

    await move("failures_since", 2)
    (jira, _) = await store.list_status()
    assert (jira.failures, jira.failures_since is not None) == (2, True)
    await move("last_error_at", 2)
    (jira, _) = await store.list_status()
    assert (jira.failures, jira.failures_since, jira.last_error_code) == (0, None, "not_executed")
    # The next failure after a day without one starts the count again.
    await store.record("jira", "write", "pipeline_error", 5)
    (jira, _) = await store.list_status()
    assert (jira.failures, jira.last_error_code) == (1, "pipeline_error")


async def test_the_pipelines_endpoint_shows_the_recorded_status(
    api: Api, database: Database
) -> None:
    await PipelineStatusStore(database).record("mock-mail", "read", "pipeline_error", 30)
    management = await api.user("management", ("support", "finance"))
    (mail,) = (await management.get("/pipelines")).json()
    assert (mail["system"], mail["direction"], mail["code"], mail["failures"]) == (
        "mock-mail",
        "read",
        "pipeline_error",
        1,
    )


# ----- live data ------------------------------------------------------------------------


async def test_the_live_check_never_extends_a_session(
    api: Api, database: Database, service: AuthService
) -> None:
    user = await api.user()
    token = user.http.cookies.get("__Host-ba_session")
    assert token is not None
    moved = "UPDATE auth.sessions SET last_seen_at = last_seen_at - interval '10 minutes'"
    async with database.transaction() as s:
        await s.execute(text(moved))

    async def idle_expiry() -> object:
        async with database.transaction() as s:
            return (await s.execute(text("SELECT idle_expires_at FROM auth.sessions"))).scalar()

    before = await idle_expiry()
    assert await service.check_session(token) is not None
    assert await idle_expiry() == before
    # The normal check extends it, as before.
    assert await service.get_session(token) is not None
    assert await idle_expiry() != before
    assert await service.check_session("unbekannt") is None


async def test_recent_event_numbers_cover_a_window_of_the_own_areas(database: Database) -> None:
    audit = AuditService(database)
    before = await audit.recent_event_numbers(("support",), 120)
    await _event(database, "support", "case.created", None)
    await _event(database, "finance", "case.created", None)
    added = await audit.recent_event_numbers(("support",), 120) - before
    assert len(added) == 1
    assert not added & await audit.recent_event_numbers(("finance",), 120)
    assert not added & await audit.recent_event_numbers(("support",), 0)


# ----- benchmark ------------------------------------------------------------------------


async def test_benchmark_runs_are_read_by_management_only(api: Api, database: Database) -> None:
    store = BenchmarkStore(database)
    run_id = await store.start(
        test_set="werkzeuge",
        model="scripted",
        judge_model=None,
        cases_total=30,
        max_usd=None,
        eur_per_usd=None,
    )
    employee = await api.user()
    assert (await employee.get("/benchmark/runs")).status_code == 403
    assert (await employee.get(f"/benchmark/runs/{run_id}")).status_code == 403

    management = await api.user("management", ("support", "finance"))
    (run,) = (await management.get("/benchmark/runs")).json()
    assert (run["id"], run["status"], run["task"], run["cases_total"]) == (
        str(run_id),
        "running",
        "triage",
        30,
    )
    detail = (await management.get(f"/benchmark/runs/{run_id}")).json()
    assert (detail["test_set"], detail["results"]) == ("werkzeuge", [])
    assert (await management.get(f"/benchmark/runs/{uuid.uuid4()}")).status_code == 404


# ----- start pages and daily counts (decision 0051) ---------------------------------------------


def _area() -> str:
    """An area of its own: events stay between tests, so each test counts only its own."""
    return "zz" + "".join(chr(ord("a") + int(digit, 16)) for digit in uuid.uuid4().hex[:10])


async def test_daily_counts_list_every_day_with_the_events_of_the_areas(database: Database) -> None:
    area, other = _area(), _area()
    for kind, code in (
        ("case.created", None),
        ("case.created", None),
        ("case.completed", None),
        ("approval.decided", "approved"),
        ("approval.decided", "rejected"),
        ("approval.expired", "expired"),
        ("model.called", "throttled"),
    ):
        await _event(database, area, kind, code)
    await _event(database, other, "case.created", None)

    days = await AuditService(database).daily_counts([area], 7)
    assert len(days) == 7
    assert [d.day for d in days] == sorted({d.day for d in days})
    today = days[-1]
    counts = (today.cases_created, today.cases_completed, today.approved, today.rejected)
    assert counts == (2, 1, 1, 1)
    assert (today.lapsed, today.errors) == (1, 1)
    assert all(d.cases_created == d.errors == 0 for d in days[:-1])


async def test_start_pages_per_person_and_the_defaults_management_sets(api: Api) -> None:
    employee = await api.user()
    page = (await employee.get("/dashboard/layout")).json()
    assert (page["source"], page["may_manage"]) == ("built_in", False)
    assert "costs" not in page["allowed"]
    assert {"open_approvals", "waiting"} <= {t["id"] for t in page["tiles"]}

    async def put(user: User, path: str, body: object) -> httpx2.Response:
        return await user.http.put(f"/api{path}", json=body, headers=user.csrf)

    own = [{"id": "waiting", "x": 0, "y": 0, "w": 12, "h": 4}]
    saved = await put(employee, "/dashboard/layout", {"tiles": own})
    assert (saved.status_code, saved.json()["source"], saved.json()["tiles"]) == (200, "own", own)
    costs = [{"id": "costs", "x": 0, "y": 0, "w": 3, "h": 3}]
    assert (await put(employee, "/dashboard/layout", {"tiles": costs})).status_code == 422
    outside = [{"id": "waiting", "x": 10, "y": 0, "w": 4, "h": 4}]
    assert (await put(employee, "/dashboard/layout", {"tiles": outside})).status_code == 422

    management = await api.user("management")
    assert (await management.get("/dashboard/roles/employee")).json()["changed"] is False
    default = {"tiles": [{"id": "recent", "x": 0, "y": 0, "w": 6, "h": 4}], "allowed": ["recent"]}
    assert (await put(employee, "/dashboard/roles/employee", default)).status_code == 403
    assert (await put(management, "/dashboard/roles/admin", default)).status_code == 404
    with_costs = {**default, "allowed": ["recent", "costs"]}
    assert (await put(management, "/dashboard/roles/employee", with_costs)).status_code == 422
    assert (await put(management, "/dashboard/roles/employee", default)).status_code == 200

    # A tile the role may no longer add disappears from the own page as well.
    page = (await employee.get("/dashboard/layout")).json()
    assert (page["source"], page["tiles"], page["allowed"]) == ("own", [], ["recent"])
    reset = await employee.http.delete("/api/dashboard/layout", headers=employee.csrf)
    assert (reset.json()["source"], reset.json()["tiles"]) == ("role", default["tiles"])


async def test_the_daily_history_keeps_costs_for_management(api: Api) -> None:
    employee, management = await api.user(), await api.user("management")
    days = (await employee.get("/dashboard/history?days=30")).json()
    assert len(days) == 30
    assert {d["costs_usd"] for d in days} == {None}
    assert None not in {d["costs_usd"] for d in (await management.get("/dashboard/history")).json()}
    assert (await employee.get("/dashboard/history?days=5")).status_code == 422
