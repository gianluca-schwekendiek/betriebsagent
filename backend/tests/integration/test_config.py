"""Operating settings (decisions 0034, 0046): stored values, history, effect without a restart,
the admin role and the API."""

import uuid
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import ANY

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.agent.interface import AGENT_TASKS, model_label, model_name
from app.api.interface import create_app
from app.approvals.interface import (
    COMMENT_TICKET,
    ApprovalService,
    Decider,
    Decision,
    InvalidActionError,
    NewApproval,
)
from app.audit.interface import AuditService
from app.auth.interface import ROLE_ADMIN, UnknownReferenceError
from app.auth.service import TEST_USERS, AuthService
from app.config.interface import ConfigConflictError, ConfigService
from app.core.db import Database
from app.core.settings import Settings
from app.privacy.interface import PrivacyService
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.test_dashboard_api import PASSWORD, Api

pytestmark = pytest.mark.anyio

DECIDER = Decider(user_id=uuid.uuid4(), roles=frozenset({"employee"}), areas=frozenset({"support"}))


# ----- stored values and history --------------------------------------------------------


async def test_values_change_and_go_back_without_a_restart(
    database: Database, migrated: Settings
) -> None:
    config, admin = ConfigService(database), uuid.uuid4()
    start = str(migrated.chat_history_messages)
    assert (await config.current(migrated)).chat_history_messages == migrated.chat_history_messages

    stored = await config.set(
        "chat_history_messages", " 3 ", expected=start, base=migrated, changed_by=admin
    )
    assert stored == "3"
    assert (await config.current(migrated)).chat_history_messages == 3
    # The same value again changes nothing and adds no history.
    await config.set("chat_history_messages", "3", expected="3", base=migrated, changed_by=admin)

    back = await config.reset(
        "chat_history_messages", expected="3", base=migrated, changed_by=admin
    )
    assert back == start
    assert (await config.current(migrated)).chat_history_messages == migrated.chat_history_messages
    history = await config.history()
    assert [(c.action, c.old_value, c.new_value) for c in history] == [
        ("reset", "3", start),
        ("set", start, "3"),
    ]
    assert {c.changed_by for c in history} == {admin}


async def test_a_value_changed_meanwhile_is_not_overwritten(
    database: Database, migrated: Settings
) -> None:
    config = ConfigService(database)
    start = migrated.ticket_system
    await config.set("ticket_system", "jira", expected=start, base=migrated, changed_by=None)
    # The second person still saw the start value.
    with pytest.raises(ConfigConflictError):
        await config.set(
            "ticket_system", "mock-tickets", expected=start, base=migrated, changed_by=None
        )
    with pytest.raises(ConfigConflictError):
        await config.reset("ticket_system", expected=start, base=migrated, changed_by=None)
    assert (await config.current(migrated)).ticket_system == "jira"


async def test_the_history_is_append_only_for_the_api(database: Database) -> None:
    config = ConfigService(database)
    await config.record("retention_days", "", "30", changed_by=None)
    for statement in ("UPDATE config.changes SET new_value = '1'", "DELETE FROM config.changes"):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with database.transaction() as s:
                await s.execute(text(statement))
    assert [c.new_value for c in await config.history()] == ["30"]


async def test_a_stored_value_that_no_longer_fits_is_ignored(
    database: Database, migrated: Settings
) -> None:
    """Only possible after a change of the rules: then the start value applies."""
    async with database.transaction() as s:
        await s.execute(
            text("INSERT INTO config.entries (key, value) VALUES ('chat_history_chars', 'viel')")
        )
    current = await ConfigService(database).current(migrated)
    assert current.chat_history_chars == migrated.chat_history_chars


# ----- effect on the approvals ----------------------------------------------------------


async def test_the_approvals_follow_the_changed_ticket_system(
    database: Database, migrated: Settings
) -> None:
    config = ConfigService(database)

    async def current() -> Settings:
        return await config.current(migrated)

    approvals = ApprovalService(database, migrated, current)
    assert (await approvals.current_policy()).ticket_system == "mock-tickets"
    new = NewApproval(
        case_id=uuid.uuid4(),
        run_no=1,
        area="support",
        action=COMMENT_TICKET,
        system="mock-tickets",
        args={"ticket_id": "T-5001", "text": "Wir prüfen das."},
        reason="unchecked model text",
        requested_by=uuid.uuid4(),
    )
    async with database.transaction() as session:
        approval_id = await approvals.create(session, new)
    assert await approvals.open_by_system() == {"mock-tickets": 1}

    await config.set(
        "ticket_system", "jira", expected="mock-tickets", base=migrated, changed_by=None
    )
    # One list per ticket system (08.12.2026): Jira has its own.
    await config.set(
        "ticket_assignees_jira",
        "Team Support=acc-1",
        expected=migrated.ticket_assignees_jira,
        base=migrated,
        changed_by=None,
    )
    policy = await approvals.current_policy()
    assert (policy.ticket_system, dict(policy.assignees)) == ("jira", {"Team Support": "acc-1"})
    # Decision 0030: the open approval for the other system can no longer be approved.
    info = await approvals.get(approval_id, DECIDER)
    with pytest.raises(InvalidActionError):
        await approvals.decide(
            approval_id, DECIDER, Decision(kind="approve", fingerprint=info.fingerprint)
        )


# ----- role admin -----------------------------------------------------------------------


async def test_the_admin_role_is_granted_and_revoked_by_the_cli_service(
    service: AuthService,
) -> None:
    email = f"{uuid.uuid4().hex}@beispiel.test"
    user_id = await service.create_user(email, "Test", PASSWORD, ("management",), ("support",))
    assert await service.grant_role(email, ROLE_ADMIN)
    assert await service.grant_role(email, ROLE_ADMIN)  # twice is fine
    info = await service.get_user_info(user_id)
    assert info is not None
    assert set(info.roles) == {"management", ROLE_ADMIN}
    assert await service.revoke_role(email, ROLE_ADMIN)
    info = await service.get_user_info(user_id)
    assert info is not None
    assert set(info.roles) == {"management"}
    assert not await service.grant_role("niemand@beispiel.test", ROLE_ADMIN)
    with pytest.raises(UnknownReferenceError):
        await service.grant_role(email, "superuser")


async def test_test_users_from_before_get_the_new_role(service: AuthService) -> None:
    leitung, name, _, areas = TEST_USERS[0]
    user_id = await service.create_user(leitung, name, PASSWORD, ("management",), areas)
    await service.seed_test_users(PASSWORD)
    info = await service.get_user_info(user_id)
    assert info is not None
    assert ROLE_ADMIN in info.roles


# ----- API -----------------------------------------------------------------------------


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


async def test_only_admins_see_and_change_the_settings(api: Api, migrated: Settings) -> None:
    management = await api.user("management", ("support", "finance"))
    assert (await management.get("/config")).status_code == 403
    assert (await management.get("/config/history")).status_code == 403
    denied = await management.http.post(
        "/api/config/chat_history_messages",
        json={"value": "3", "expected": "10"},
        headers=management.csrf,
    )
    assert denied.status_code == 403

    admin = await api.user(ROLE_ADMIN)
    page = (await admin.get("/config")).json()
    keys = [entry["key"] for entry in page["entries"]]
    assert keys == [
        "ticket_system",
        "ticket_assignees",
        "ticket_assignees_jira",
        "ticket_assignees_zammad",
        "crm_system",
        "erp_system",
        "accounting_system",
        "mail_system",
        "invoice_accounts_lexware",
        "agent_daily_cost_limit_usd",
        "eur_per_usd",
        "chat_history_messages",
        "chat_history_chars",
        "retention_days",
        "retention_days_articles",
        "retention_days_settings_history",
        "retention_days_mails",
    ]
    assert page["info"]["model_mode"] == migrated.agent_model_mode
    assert set(page["info"]["models"]) == {"support", "triage", "invoice", "phone", "mail"}
    # The model each task uses in the mode of the tests, and its name instead of the ID.
    for task in AGENT_TASKS:
        model = page["info"]["models"][task]
        assert model == model_name(migrated, task)
        assert page["info"]["model_labels"][task] == model_label(model)
    assert (page["info"]["vertex_project"], page["info"]["vertex_location"]) == (
        migrated.vertex_project,
        "eu",
    )
    # Every system approvals write to (decisions 0030, 0055).
    written_to = (
        "gmail",
        "imap",
        "jira",
        "lexware",
        "mock-accounting",
        "mock-mail",
        "mock-tickets",
        "zammad",
    )
    assert page["open_approvals"] == dict.fromkeys(written_to, 0)
    # Without the CSRF token, nothing changes.
    no_token = await admin.http.post(
        "/api/config/chat_history_messages", json={"value": "3", "expected": "10"}
    )
    assert no_token.status_code == 403


async def test_only_ticket_systems_that_are_set_up_can_be_chosen(
    api: Api, database: Database
) -> None:
    """Decisions 0030, 0053: without a connection Zammad cannot be chosen; the mock always can."""
    admin = await api.user(ROLE_ADMIN)
    page = (await admin.get("/config")).json()
    assert "mock-tickets" in page["usable_ticket_systems"]
    assert "zammad" not in page["usable_ticket_systems"]
    start = next(entry["value"] for entry in page["entries"] if entry["key"] == "ticket_system")
    refused = await admin.http.post(
        "/api/config/ticket_system",
        json={"value": "zammad", "expected": start},
        headers=admin.csrf,
    )
    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        "Dieses Ticketsystem ist nicht angeschlossen. Bitte zuerst auf der Seite Pipelines "
        "anschließen.",
    )
    # Connected on the page Pipelines, it can be chosen.
    async with database.transaction() as s:
        await s.execute(
            text(
                "INSERT INTO connectors.connections (system, site, status)"
                " VALUES ('zammad', 'http://mocks:8100/zammad', 'connected')"
            )
        )
    assert "zammad" in (await admin.get("/config")).json()["usable_ticket_systems"]
    chosen = await admin.http.post(
        "/api/config/ticket_system",
        json={"value": "zammad", "expected": start},
        headers=admin.csrf,
    )
    assert chosen.status_code == 200


async def test_only_systems_that_are_set_up_can_be_chosen_for_each_kind(
    api: Api, database: Database
) -> None:
    """Decision 0055: CRM, ERP, accounting and mailbox like the ticket system."""
    admin = await api.user(ROLE_ADMIN)
    page = (await admin.get("/config")).json()
    assert {"mock-crm", "mock-erp", "mock-accounting", "mock-mail"} <= set(page["usable_systems"])
    assert "hubspot" not in page["usable_systems"]

    async def choose(key: str, value: str, expected: str) -> tuple[int, Any]:
        response = await admin.http.post(
            f"/api/config/{key}", json={"value": value, "expected": expected}, headers=admin.csrf
        )
        return response.status_code, response.json()

    assert await choose("crm_system", "hubspot", "mock-crm") == (
        422,
        {
            "detail": "Dieses System ist nicht angeschlossen. Bitte zuerst auf der Seite"
            " Pipelines anschließen."
        },
    )
    assert await choose("erp_system", "odoo", "mock-erp") == (
        422,
        {"detail": "ERP: mock-erp oder erpnext."},
    )
    async with database.transaction() as s:
        await s.execute(
            text(
                "INSERT INTO connectors.connections (system, site, status)"
                " VALUES ('hubspot', 'https://api.hubapi.com', 'connected')"
            )
        )
    assert "hubspot" in (await admin.get("/config")).json()["usable_systems"]
    status, chosen = await choose("crm_system", "hubspot", "mock-crm")
    assert status == 200
    entry = next(entry for entry in chosen["entries"] if entry["key"] == "crm_system")
    assert (entry["value"], entry["start_value"], entry["changed"]) == (
        "hubspot",
        "mock-crm",
        True,
    )
    (change, *_) = (await admin.get("/config/history")).json()
    assert (change["key"], change["old_value"], change["new_value"]) == (
        "crm_system",
        "mock-crm",
        "hubspot",
    )


async def test_lexware_categories_are_checked_and_stored_in_one_form(api: Api) -> None:
    admin = await api.user(ROLE_ADMIN)

    async def post(value: str, expected: str) -> tuple[int, Any]:
        response = await admin.http.post(
            "/api/config/invoice_accounts_lexware",
            json={"value": value, "expected": expected},
            headers=admin.csrf,
        )
        return response.status_code, response.json()

    status, body = await post("6815=1,6815=2", "")
    assert (status, body["detail"]) == (
        422,
        "Konten für Lexware: jedes Konto als Kontonummer=Kategorie-ID, durch Kommas getrennt;"
        " jede Kontonummer nur einmal.",
    )
    status, body = await post(" 6815 = cat-1 ,6800=cat-2", "")
    assert status == 200
    entry = next(e for e in body["entries"] if e["key"] == "invoice_accounts_lexware")
    assert entry["value"] == "6815=cat-1,6800=cat-2"


async def test_admins_change_values_that_apply_at_once(api: Api) -> None:
    admin = await api.user(ROLE_ADMIN)

    async def post(path: str, body: dict[str, str]) -> tuple[int, object]:
        response = await admin.http.post(f"/api/config{path}", json=body, headers=admin.csrf)
        return response.status_code, response.json()

    status, _ = await post("/ticket_assignees", {"value": "Anna=a-1, Ben=b-2", "expected": ""})
    assert status == 200
    options = (await admin.get("/ticket-options")).json()
    assert options["assignees"] == [{"name": "Anna", "id": "a-1"}, {"name": "Ben", "id": "b-2"}]
    # The e2e tests read the mailbox here before they send anything (decision 0060).
    assert options["mail_system"] == "mock-mail"

    stored = "Anna=a-1,Ben=b-2"
    status, body = await post("/ticket_assignees", {"value": "Anna", "expected": stored})
    assert status == 422
    assert "Name=ID" in str(body)
    status, body = await post("/ticket_assignees", {"value": "Anna=a-1", "expected": ""})
    assert status == 409
    assert "inzwischen geändert" in str(body)
    assert (await post("/unbekannt", {"value": "1", "expected": ""}))[0] == 404

    status, _ = await post("/ticket_assignees/reset", {"expected": "Anna=a-1,Ben=b-2"})
    assert status == 200
    options = (await admin.get("/ticket-options")).json()
    assert [a["name"] for a in options["assignees"]] == ["support-1", "support-2"]

    # The retention period lives in the privacy module; its history is recorded here.
    status, page = await post("/retention_days", {"value": "30", "expected": ""})
    assert status == 200
    retention = next(e for e in page["entries"] if e["key"] == "retention_days")  # type: ignore[index]
    assert (retention["value"], retention["start_value"]) == ("30", None)
    assert (await post("/retention_days", {"value": "0", "expected": "30"}))[0] == 422
    assert (await post("/retention_days/reset", {"expected": "30"}))[0] == 422
    assert (await post("/retention_days", {"value": "", "expected": "30"}))[0] == 200

    history = (await admin.get("/config/history")).json()
    assert [(h["key"], h["action"], h["new_value"]) for h in history] == [
        ("retention_days", "set", ""),
        ("retention_days", "set", "30"),
        ("ticket_assignees", "reset", ""),
        ("ticket_assignees", "set", "Anna=a-1,Ben=b-2"),
    ]
    assert {h["changed_by_name"] for h in history} == {"Test admin"}
    # Decision 0049: articles and this history have their own periods, kept the same way.
    status, page = await post("/retention_days_articles", {"value": "90", "expected": ""})
    periods = {e["key"]: e["value"] for e in page["entries"] if e["key"].startswith("retention")}  # type: ignore[index]
    assert (status, periods) == (
        200,
        {
            "retention_days": "",
            "retention_days_articles": "90",
            "retention_days_settings_history": "",
            "retention_days_mails": "",
        },
    )
    assert (await post("/retention_days_settings_history/reset", {"expected": ""}))[0] == 422
    assert (await post("/retention_days_articles", {"value": "", "expected": "90"}))[0] == 200


async def test_the_export_contains_the_changes_and_deletion_keeps_them(
    database: Database, migrated: Settings, service: AuthService
) -> None:
    email = f"{uuid.uuid4().hex}@beispiel.test"
    user_id = await service.create_user(email, "Test admin", PASSWORD, (ROLE_ADMIN,), ())
    config = ConfigService(database)
    start = str(migrated.chat_history_chars)
    await config.set("chat_history_chars", "500", expected=start, base=migrated, changed_by=user_id)
    privacy = PrivacyService(
        database, service, AuditService(database), ApprovalService(database, migrated)
    )
    exported = await privacy.export_person(email)
    assert exported is not None
    assert [
        (c["key"], c["action"], c["old_value"], c["new_value"])
        for c in exported["settings_changes"]  # type: ignore[attr-defined]
    ] == [("chat_history_chars", "set", start, "500")]

    assert await service.delete_person(email)
    # Like decisions on approvals (0024): the history stays, the name becomes unknown.
    assert [c.changed_by for c in await config.history()] == [user_id]


async def test_a_person_of_the_assignees_is_exported_and_erased(
    database: Database, migrated: Settings
) -> None:
    """Decision 0049: names in TICKET_ASSIGNEES belong to people who need not have an account."""
    config = ConfigService(database)
    start = migrated.ticket_assignees
    both = await config.set(
        "ticket_assignees", "Anna=a-1, Ben=b-2", expected=start, base=migrated, changed_by=None
    )
    await config.set("ticket_assignees", "Anna=a-1", expected=both, base=migrated, changed_by=None)

    exported = await config.export_assignee("Ben", migrated)
    assert exported == {
        "name": "Ben",
        "lists": {
            "ticket_assignees": {
                "current_id": None,
                "in_start_value": False,
                "history": [
                    {"changed_at": ANY, "action": "set", "id_before": None, "id_after": "b-2"},
                    {"changed_at": ANY, "action": "set", "id_before": "b-2", "id_after": None},
                ],
            }
        },
    }
    # Only this person: the other people of a value are not part of the export.
    assert "Anna" not in str(exported)
    assert await config.export_assignee("Carla", migrated) is None

    erased = await config.erase_assignee("Anna", migrated)
    assert (erased.removed_from_current, erased.history_entries, erased.in_start_value) == (
        True,
        2,
        False,
    )
    assert (await config.current(migrated)).ticket_assignees == ""
    values = [(c.old_value, c.new_value) for c in await config.history()]
    assert all("Anna" not in old + new and "a-1" not in old + new for old, new in values)
    # The newest entry records the removal without naming the person; Ben stays as he was.
    assert values[0] == ("[gelöscht]", "")
    assert ("[gelöscht],Ben=b-2", "[gelöscht]") in values
    assert await config.export_assignee("Anna", migrated) is None


async def test_a_person_is_exported_and_erased_in_every_list_of_people(
    database: Database, migrated: Settings
) -> None:
    """One list per ticket system (08.12.2026): export and erasure look into all of them."""
    config = ConfigService(database)
    await config.set(
        "ticket_assignees_zammad",
        "Anna=3, Ben=4",
        expected=migrated.ticket_assignees_zammad,
        base=migrated,
        changed_by=None,
    )
    base = migrated.model_copy(update={"ticket_assignees_jira": "Anna=acc-1"})
    exported = await config.export_assignee("Anna", base)
    assert exported is not None
    assert {key: entry["current_id"] for key, entry in exported["lists"].items()} == {
        "ticket_assignees_jira": "acc-1",
        "ticket_assignees_zammad": "3",
    }
    erased = await config.erase_assignee("Anna", base)
    assert (erased.removed_from_current, erased.in_start_value) == (True, True)
    current = await config.current(base)
    assert (current.ticket_assignees_jira, current.ticket_assignees_zammad) == ("", "Ben=4")
    values = [(c.old_value, c.new_value) for c in await config.history()]
    assert all("Anna" not in old + new for old, new in values)


async def test_a_person_only_in_the_start_value_is_removed_by_an_entry(
    database: Database, migrated: Settings
) -> None:
    config = ConfigService(database)
    base = migrated.model_copy(update={"ticket_assignees": "Anna=a-1,Ben=b-2"})
    erased = await config.erase_assignee("Ben", base)
    # The app cannot change .env: the entry overrides it, and the CLI names the start value.
    assert (erased.removed_from_current, erased.in_start_value) == (True, True)
    assert (await config.current(base)).ticket_assignees == "Anna=a-1"


async def test_every_change_of_the_retention_period_is_in_the_history(
    database: Database, migrated: Settings, service: AuthService
) -> None:
    """The command line as well as the settings page (decision 0046)."""
    privacy = PrivacyService(
        database, service, AuditService(database), ApprovalService(database, migrated)
    )
    await privacy.set_retention_days(None)
    config = ConfigService(database)
    before = len(await config.history())

    await privacy.set_retention_days(30)  # like `app.privacy.cli set-retention --days 30`
    await privacy.set_retention_days(30)  # unchanged: no entry
    admin = uuid.uuid4()
    await privacy.set_retention_days(None, changed_by=admin)
    with pytest.raises(DBAPIError):
        await privacy.set_retention_days(0)  # refused by the database: no entry either

    history = await config.history()
    changes = history[: len(history) - before]
    assert [(c.key, c.old_value, c.new_value, c.changed_by) for c in changes] == [
        ("retention_days", "30", "", admin),
        ("retention_days", "", "30", None),
    ]
    assert await privacy.get_retention_days() is None
