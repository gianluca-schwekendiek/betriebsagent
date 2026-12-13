"""Cases and approvals through the HTTP API: login, CSRF, roles, areas and error codes."""

import uuid
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote

import httpx2
import pyotp
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from app.agent.interface import AgentResult, SourceRef
from app.api.interface import create_app
from app.auth.service import AuthService
from app.connectors.interface import WriteOutcomeUnknownError
from app.core.db import Database
from app.core.settings import Settings
from app.workflows import interface as workflows_interface
from app.workflows.execution import ActionExecutor
from tests import invoice_samples as samples
from tests.integration.fakes import PROPOSAL, PROPOSAL_ARGS, FakeEngine, FakeModel, FakeWriter
from tests.integration.helpers import ORIGIN, setup_code, wait_until

pytestmark = pytest.mark.anyio

PASSWORD = "ein-langes-test-passwort"
REQUEST = "<b>Der Drucker</b> druckt nicht."
# An answer found with all rights of the person who asked, here management.
MANAGEMENT_ANSWER = AgentResult(
    outcome="answer",
    code="ok",
    model="fake",
    text="Das Budget steht [Q1].",
    sources=(
        SourceRef(
            label="Q1",
            source="files",
            external_id="leitung/budget.md",
            title="Budget",
            heading="Planung",
        ),
    ),
)


class User:
    """A signed-in user with their own session."""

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

    async def post(self, path: str, body: object) -> httpx2.Response:
        return await self.http.post(f"/api{path}", json=body, headers=self.csrf)


class Api:
    def __init__(self, app: FastAPI, service: AuthService, writer: FakeWriter) -> None:
        self.app = app
        self.service = service
        self.writer = writer
        self.clients: list[httpx2.AsyncClient] = []

    def client(self) -> httpx2.AsyncClient:
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        )
        self.clients.append(http)
        return http

    async def user(self, role: str = "employee", area: str = "support") -> User:
        email = f"{uuid.uuid4().hex}@beispiel.test"
        await self.service.create_user(email, f"Test {role} {area}", PASSWORD, (role,), (area,))
        user = User(self.client(), email)
        await user.sign_in(await setup_code(self.service, email))
        return user

    async def waiting(self, user: User) -> dict[str, Any]:
        """A new case whose approval waits for a decision."""
        body = {"request_id": str(uuid.uuid4()), "text": REQUEST}
        created = await user.post("/cases", body)
        assert created.status_code == 201
        return await self.until(user, created.json()["id"], "waiting")

    async def until(self, user: User, case_id: str, status: str) -> dict[str, Any]:
        async def reached() -> bool:
            current = (await user.get(f"/cases/{case_id}")).json()["status"]
            return bool(current == status)

        await wait_until(reached)
        result: dict[str, Any] = (await user.get(f"/cases/{case_id}")).json()
        return result


@pytest.fixture
async def api(
    migrated: Settings,
    database: Database,
    service: AuthService,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Api]:
    # A test can choose the model result with indirect parametrization; by default a proposal.
    result: AgentResult = getattr(request, "param", PROPOSAL)
    writer = FakeWriter()
    monkeypatch.setattr(
        workflows_interface.WorkflowRuntime.__init__,
        "__kwdefaults__",
        {"executor": ActionExecutor(migrated, writer.open)},
    )
    app = create_app(
        settings=migrated.model_copy(update={"dispatcher_interval_seconds": 0.1}),
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: FakeModel(result),
    )
    async with app.router.lifespan_context(app):
        created = Api(app, service, writer)
        yield created
        for client in created.clients:
            await client.aclose()


def _decision(case: dict[str, Any], kind: str = "approve", **fields: Any) -> dict[str, Any]:
    return {"kind": kind, "fingerprint": case["approvals"][0]["fingerprint"], **fields}


def _path(case: dict[str, Any], action: str = "") -> str:
    return f"/approvals/{case['approvals'][0]['id']}{action}"


# ----- deleted and inactive accounts --------------------------------------------------


async def test_only_deleted_users_are_called_deleted(api: Api, database: Database) -> None:
    requester, colleague = await api.user(), await api.user("management")
    case = await api.waiting(requester)

    async def shown_name() -> str:
        response = await colleague.get(f"/cases/{case['id']}")
        current = response.json()
        names = {current["requested_by"], current["events"][0]["actor_name"]}
        assert len(names) == 1
        return str(names.pop())

    async with database.transaction() as session:
        statement = text("UPDATE auth.users SET is_active = false WHERE email = :email")
        await session.execute(statement, {"email": requester.email})
    assert (await requester.get("/cases")).status_code == 401
    assert await shown_name() == "Test employee support"
    await api.service.delete_person(requester.email)
    assert await shown_name() == "gelöschter Nutzer"


async def test_no_case_is_stored_if_the_account_is_deleted_during_the_request(
    api: Api, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await api.user()
    auth = api.app.state.services.auth
    get_user_info, was_deleted = auth.get_user_info, False

    async def delete_after_the_login_check(user_id: uuid.UUID) -> Any:
        nonlocal was_deleted
        info = await get_user_info(user_id)
        if not was_deleted:
            was_deleted = await auth.delete_person(user.email)
        return info

    monkeypatch.setattr(auth, "get_user_info", delete_after_the_login_check)
    response = await user.post("/cases", {"request_id": str(uuid.uuid4()), "text": REQUEST})
    assert (was_deleted, response.status_code) == (True, 401)
    async with database.transaction() as session:
        count = await session.execute(text("SELECT count(*) FROM workflows.cases"))
        assert count.scalar_one() == 0


# ----- the whole process --------------------------------------------------------------


async def test_request_approval_and_history(api: Api) -> None:
    requester, manager = await api.user(), await api.user("management")
    case = await api.waiting(requester)
    (approval,) = case["approvals"]
    assert (case["title"], case["request_text"]) == (REQUEST, REQUEST)
    assert (approval["proposed_args"], approval["system"]) == (PROPOSAL_ARGS, "mock-tickets")
    assert approval["can_decide"] is True
    assert api.writer.writes == []

    open_approvals = (await manager.get("/approvals")).json()
    assert [item["id"] for item in open_approvals] == [approval["id"]]
    decided = await manager.post(_path(case, "/decision"), _decision(case))
    assert (decided.status_code, decided.json()["status"]) == (200, "approved")

    done = await api.until(requester, case["id"], "completed")
    assert len(api.writer.writes) == 1
    assert done["approvals"][0]["execution"]["external_id"] == "T-1"
    assert done["approvals"][0]["decided_by"] == "Test management support"
    assert [event["kind"] for event in done["events"]] == [
        "case.created",
        "model.called",
        "approval.requested",
        "case.waiting",
        "approval.decided",
        "execution.started",
        "execution.executed",
        "case.completed",
    ]
    assert done["events"][1]["cost_usd"] is None
    assert done["events"][4]["actor_name"] == "Test management support"
    assert (await manager.get("/approvals")).json() == []
    assert len((await manager.get("/approvals?scope=all")).json()) == 1
    assert [item["id"] for item in (await manager.get("/cases")).json()] == [case["id"]]


async def test_change_and_reject(api: Api) -> None:
    user = await api.user()
    changed_case, rejected_case = await api.waiting(user), await api.waiting(user)
    changed = PROPOSAL_ARGS | {"subject": "Neuer Betreff"}
    body = _decision(changed_case, "change", args=changed)
    assert (await user.post(_path(changed_case, "/decision"), body)).status_code == 200
    rejected = await user.post(
        _path(rejected_case, "/decision"), _decision(rejected_case, "reject")
    )
    assert rejected.json()["status"] == "rejected"
    await api.until(user, changed_case["id"], "completed")
    await api.until(user, rejected_case["id"], "needs_human")
    ((_, draft),) = api.writer.writes
    assert draft.subject == "Neuer Betreff"


async def test_repeated_requests_have_no_second_effect(api: Api) -> None:
    user = await api.user()
    body = {"request_id": str(uuid.uuid4()), "text": REQUEST}
    first, second = await user.post("/cases", body), await user.post("/cases", body)
    assert first.json()["id"] == second.json()["id"]
    assert (await user.post("/cases", body | {"text": "Anders"})).status_code == 409

    case = await api.until(user, first.json()["id"], "waiting")
    for _ in range(3):
        assert (await user.post(_path(case, "/decision"), _decision(case))).status_code == 200
    await api.until(user, case["id"], "completed")
    again = await user.post(_path(case, "/decision"), _decision(case))
    assert again.status_code == 200
    assert len(api.writer.writes) == 1


async def test_unknown_outcome_is_resolved_by_a_person(api: Api, database: Database) -> None:
    async def fail() -> None:
        raise WriteOutcomeUnknownError

    api.writer.before = fail
    user = await api.user()
    case = await api.waiting(user)
    await user.post(_path(case, "/decision"), _decision(case))
    await api.until(user, case["id"], "unclear")
    body = {"resolution": "executed", "reason": "Im Mock gefunden", "external_id": "T-9"}
    early = await user.post(_path(case, "/resolution"), body)
    assert (early.status_code, early.json()["code"]) == (409, "too_early")

    async with database.transaction() as session:
        await session.execute(
            text("UPDATE approvals.executions SET deadline_at = clock_timestamp()")
        )
    invalid = await user.post(_path(case, "/resolution"), body | {"external_id": None})
    assert (invalid.status_code, invalid.json()["fields"]) == (422, ["external_id"])
    resolved = await user.post(_path(case, "/resolution"), body)
    assert resolved.status_code == 200
    assert resolved.json()["execution"]["resolved_by"] == "Test employee support"
    await api.until(user, case["id"], "completed")
    assert len(api.writer.writes) == 1


# ----- errors -------------------------------------------------------------------------


async def test_conflicts_and_invalid_values(api: Api) -> None:
    user = await api.user()
    case = await api.waiting(user)
    path = _path(case, "/decision")
    outdated = await user.post(path, _decision(case) | {"fingerprint": "0" * 64})
    assert (outdated.status_code, outdated.json()["code"]) == (409, "outdated")
    invalid = await user.post(path, _decision(case, "change", args={"subject": ""}))
    assert invalid.status_code == 422
    assert "subject" in invalid.json()["fields"]
    assert (await user.get(_path(case))).json()["status"] == "pending"

    await user.post(path, _decision(case, "reject"))
    conflict = await user.post(path, _decision(case))
    assert (conflict.status_code, conflict.json()["code"]) == (409, "rejected")
    nothing = await user.post(
        _path(case, "/resolution"), {"resolution": "not_executed", "reason": "x"}
    )
    assert (nothing.status_code, nothing.json()["code"]) == (409, "not_unknown")


@pytest.mark.parametrize(
    "fields",
    [
        {"decided_by": str(uuid.uuid4())},
        {"user_id": str(uuid.uuid4())},
        {"roles": ["management"]},
        {"system": "jira"},
        {"status": "approved"},
        {"fingerprint": "short"},
        {"kind": "approve_all"},
    ],
    ids=str,
)
async def test_clients_cannot_send_other_fields(api: Api, fields: dict[str, Any]) -> None:
    user = await api.user()
    case = await api.waiting(user)
    response = await user.post(_path(case, "/decision"), _decision(case) | fields)
    assert response.status_code == 422
    assert (await user.get(_path(case))).json()["status"] == "pending"


@pytest.mark.parametrize("request_text", ["", "   ", "x" * 10_001, "a\x00b"])
async def test_invalid_request_texts(api: Api, request_text: str) -> None:
    user = await api.user()
    body = {"request_id": str(uuid.uuid4()), "text": request_text}
    assert (await user.post("/cases", body)).status_code == 422
    assert (await user.get("/cases")).json() == []


# ----- rights -------------------------------------------------------------------------


async def test_all_endpoints_need_a_full_login(api: Api) -> None:
    case = await api.waiting(await api.user())
    paths = ["/cases", f"/cases/{case['id']}", "/approvals", _path(case)]
    half = User(api.client(), f"{uuid.uuid4().hex}@beispiel.test")
    await api.service.create_user(half.email, "Halb", PASSWORD, ("employee",), ("support",))
    await half.http.post("/api/auth/login", json={"email": half.email, "password": PASSWORD})
    await half.refresh()
    for user in (User(api.client(), ""), half):
        for path in paths:
            assert (await user.get(path)).status_code == 401, path
        create = {"request_id": str(uuid.uuid4()), "text": REQUEST}
        assert (await user.post("/cases", create)).status_code == 401
        assert (await user.post(_path(case, "/decision"), _decision(case))).status_code == 401
        resolution = {"resolution": "not_executed", "reason": "x"}
        assert (await user.post(_path(case, "/resolution"), resolution)).status_code == 401


async def test_writes_need_csrf_token_and_same_origin(api: Api) -> None:
    user = await api.user()
    case = await api.waiting(user)
    requests = [
        ("/cases", {"request_id": str(uuid.uuid4()), "text": REQUEST}),
        (_path(case, "/decision"), _decision(case)),
        (_path(case, "/resolution"), {"resolution": "not_executed", "reason": "x"}),
    ]
    wrong_headers = [
        {},
        {"X-CSRF-Token": "wrong"},
        user.csrf | {"Origin": "https://evil.example"},
        user.csrf | {"Sec-Fetch-Site": "cross-site"},
    ]
    for path, body in requests:
        for headers in wrong_headers:
            response = await user.http.post(f"/api{path}", json=body, headers=headers)
            assert response.status_code == 403, (path, headers)
    assert (await user.get(_path(case))).json()["status"] == "pending"
    assert len((await user.get("/cases")).json()) == 1


async def test_other_areas_see_nothing(api: Api) -> None:
    case = await api.waiting(await api.user())
    outsider = await api.user("management", "finance")
    assert (await outsider.get("/cases")).json() == []
    assert (await outsider.get("/approvals?scope=all")).json() == []
    assert (await outsider.get(f"/cases/{case['id']}")).status_code == 404
    assert (await outsider.get(_path(case))).status_code == 404
    decision = await outsider.post(_path(case, "/decision"), _decision(case))
    resolution = {"resolution": "not_executed", "reason": "x"}
    resolved = await outsider.post(_path(case, "/resolution"), resolution)
    assert (decision.status_code, resolved.status_code) == (404, 404)
    create = {"request_id": str(uuid.uuid4()), "text": REQUEST}
    assert (await outsider.post("/cases", create)).status_code == 403


@pytest.mark.parametrize("api", [MANAGEMENT_ANSWER], indirect=True)
async def test_test_form_cases_hide_their_content_from_others(api: Api) -> None:
    requester, colleague = await api.user("management"), await api.user()
    marker = uuid.uuid4().hex
    body = {"request_id": str(uuid.uuid4()), "text": f"Vertraulich {marker}"}
    created = await requester.post("/cases", body)
    assert created.status_code == 201
    own = await api.until(requester, created.json()["id"], "completed")
    assert marker in own["request_text"]
    assert own["answer_text"] == "Das Budget steht [Q1]."
    assert [source["external_id"] for source in own["answer_sources"]] == ["leitung/budget.md"]

    other = await colleague.get(f"/cases/{own['id']}")
    assert other.status_code == 200
    for hidden in (marker, "Budget", "leitung/budget.md"):
        assert hidden not in other.text
    assert other.json()["request_text"].startswith("Anfrage aus dem Testformular")
    assert (other.json()["answer_text"], other.json()["answer_sources"]) == (None, [])
    titles = [case["title"] for case in (await colleague.get("/cases")).json()]
    assert all(marker not in title for title in titles)


@pytest.mark.parametrize("api", [MANAGEMENT_ANSWER], indirect=True)
async def test_requested_mails_hide_their_content_from_others(api: Api) -> None:
    """The agent wrote with the rights of the person who asked (decision 0060)."""
    requester, colleague = await api.user("management"), await api.user()
    marker = uuid.uuid4().hex
    created = await requester.http.post(
        "/api/mail/draft",
        json={"recipients": ["kunde@beispiel.test"], "wish": f"Vertraulich {marker}"},
        headers=requester.csrf | {"X-Request-Id": str(uuid.uuid4())},
    )
    assert created.status_code == 200, created.text
    own = await api.until(requester, created.json()["id"], "completed")
    assert marker in own["request_text"]
    other = await colleague.get(f"/cases/{own['id']}")
    assert other.status_code == 200
    for hidden in (marker, "Budget", "leitung/budget.md"):
        assert hidden not in other.text
    assert other.json()["request_text"].startswith("Mail von der KI")
    assert marker not in (await colleague.get("/cases")).text


async def test_wrong_role_may_look_but_not_act(api: Api) -> None:
    case = await api.waiting(await api.user())
    accountant = await api.user("accounting")
    assert (await accountant.get(_path(case))).json()["can_decide"] is False
    decision = await accountant.post(_path(case, "/decision"), _decision(case))
    create = {"request_id": str(uuid.uuid4()), "text": REQUEST}
    assert decision.status_code == 403
    assert (await accountant.post("/cases", create)).status_code == 403


async def test_lost_rights_apply_immediately(api: Api, database: Database) -> None:
    user = await api.user()
    case = await api.waiting(user)
    async with database.transaction() as session:
        await session.execute(text("DELETE FROM auth.user_areas"))
    assert (await user.get(_path(case))).status_code == 404
    decision = await user.post(_path(case, "/decision"), _decision(case))
    assert decision.status_code == 404


async def test_deleted_users_are_not_named(api: Api) -> None:
    requester, other = await api.user(), await api.user()
    case = await api.waiting(requester)
    assert await api.service.delete_person(requester.email)
    seen = (await other.get(f"/cases/{case['id']}")).json()
    assert seen["requested_by"] == "gelöschter Nutzer"
    assert seen["events"][0]["actor_name"] == "gelöschter Nutzer"


# ----- incoming invoices (milestone 6) --------------------------------------------------


async def _upload(
    user: User, content: bytes, *, name: str = "Rechnung März.xml", kind: str = "application/xml"
) -> httpx2.Response:
    headers = user.csrf | {
        "Content-Type": kind,
        "X-Request-Id": str(uuid.uuid4()),
        "X-File-Name": quote(name),
    }
    return await user.http.post("/api/invoices", content=content, headers=headers)


async def test_accounting_uploads_an_invoice_and_sees_it(api: Api) -> None:
    accountant = await api.user("accounting", "finance")
    created = await _upload(accountant, samples.ubl(samples.PO_4007))
    assert created.status_code == 201
    body = created.json()
    assert (body["file_name"], body["source"], body["case"]["task"]) == (
        "Rechnung März.xml",
        "upload",
        "invoice",
    )
    assert "content" not in body
    listed = (await accountant.get("/invoices")).json()
    assert [item["case"]["id"] for item in listed] == [body["case"]["id"]]
    detail = await accountant.get(f"/invoices/{body['case']['id']}")
    assert detail.json()["sha256"] == body["sha256"]
    options = (await accountant.get("/invoice-options")).json()
    assert {"number": "6800", "name": "Porto und Versand"} in options["accounts"]


async def test_invoices_are_only_for_finance(api: Api) -> None:
    accountant = await api.user("accounting", "finance")
    created = (await _upload(accountant, samples.ubl(samples.PO_4007))).json()
    support = await api.user()
    assert (await _upload(support, samples.ubl(samples.PO_4007))).status_code == 403
    assert (await support.get(f"/invoices/{created['case']['id']}")).status_code == 404
    assert (await support.get("/invoices")).json() == []
    management = await api.user("management", "finance")
    assert (await management.get(f"/invoices/{created['case']['id']}")).status_code == 200


async def test_uploads_need_csrf_and_a_pdf_or_xml(api: Api) -> None:
    accountant = await api.user("accounting", "finance")
    accountant.csrf = {}
    assert (await _upload(accountant, samples.ubl(samples.PO_4007))).status_code == 403
    await accountant.refresh()
    assert (await _upload(accountant, b"text", kind="text/plain")).status_code == 415
    not_pdf = await _upload(accountant, samples.NOT_A_PDF, kind="application/pdf")
    assert not_pdf.status_code == 422
    too_large = await _upload(accountant, b"<" + b"x" * 5_000_000)
    assert too_large.status_code == 413
    assert (await accountant.get("/invoices")).json() == []
