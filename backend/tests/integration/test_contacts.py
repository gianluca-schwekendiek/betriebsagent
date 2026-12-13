"""Contacts with levels (decision 0063): rules of the entries, the level of a sender, the
history, and the page for management in support."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest

from app.api.interface import create_app
from app.auth.service import AuthService
from app.connectors.interface import Address, Contact, NotFoundError
from app.contacts.interface import (
    ContactConflictError,
    ContactExistsError,
    ContactService,
    InvalidContactError,
    SenderAccess,
)
from app.core.db import Database
from app.core.settings import Settings
from app.workflows import customers as customer_directory
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.test_dashboard_api import Api

pytestmark = pytest.mark.anyio


def _domain() -> str:
    return f"{uuid.uuid4().hex[:12]}.beispiel.test"


async def _add(
    contacts: ContactService, pattern: str, level: Any, customer: str | None = None
) -> uuid.UUID:
    entry = await contacts.create(
        pattern=pattern, level=level, customer_id=customer, customer_name=None, changed_by=None
    )
    return entry.id


async def test_the_address_wins_over_its_domain_and_own_needs_the_sender_check(
    database: Database,
) -> None:
    contacts, domain = ContactService(database), _domain()
    await _add(contacts, domain, "own", "K-1001")
    await _add(contacts, f"Chef@{domain.upper()}", "public")
    await _add(contacts, f"gesperrt@{domain}", "blocked")

    own = SenderAccess(level="own", customer_id="K-1001")
    public = SenderAccess(level="public")
    assert await contacts.access_for(f"Anna@{domain}", authenticated=True) == own
    # Without a passed sender check, the address could be forged: public knowledge only.
    assert await contacts.access_for(f"anna@{domain}", authenticated=False) == public
    assert await contacts.access_for(f"chef@{domain}", authenticated=True) == public
    # Blocked applies always: claiming the address gains nothing.
    blocked = SenderAccess(level="blocked")
    assert await contacts.access_for(f"gesperrt@{domain}", authenticated=False) == blocked
    # Only the domain itself, not its subdomains; unknown senders get public knowledge.
    assert await contacts.access_for(f"anna@mail.{domain}", authenticated=True) == public
    assert await contacts.access_for("fremd@woanders.test", authenticated=True) == public
    assert await contacts.access_for("kein-absender", authenticated=True) == public


@pytest.mark.parametrize(
    ("pattern", "level", "customer"),
    [
        ("", "public", None),
        ("kein absender", "public", None),
        ("@", "public", None),
        ("a@b", "public", None),
        ("a@kunde.test", "own", None),
        ("a@kunde.test", "own", "K 1001"),
        ("a@kunde.test", "public", "K-1001"),
        ("a@kunde.test", "blocked", "K-1001"),
    ],
)
async def test_entries_follow_the_rules(
    database: Database, pattern: str, level: Any, customer: str | None
) -> None:
    with pytest.raises(InvalidContactError):
        await _add(ContactService(database), pattern, level, customer)


async def test_changes_need_the_shown_version_and_stay_in_the_history(
    database: Database,
) -> None:
    contacts, domain = ContactService(database), _domain()
    person = uuid.uuid4()
    entry = await contacts.create(
        pattern=domain, level="public", customer_id=None, customer_name=None, changed_by=person
    )
    assert entry.pattern == f"@{domain}"
    with pytest.raises(ContactExistsError):
        await _add(contacts, f"@{domain.upper()}", "blocked")

    changed = await contacts.update(
        entry.id,
        level="own",
        customer_id="K-1001",
        customer_name="Firma  Beispiel",
        expected_version=1,
        changed_by=person,
    )
    assert (changed.version, changed.customer_name) == (2, "Firma Beispiel")
    with pytest.raises(ContactConflictError):
        await contacts.update(
            entry.id,
            level="public",
            customer_id=None,
            customer_name=None,
            expected_version=1,
            changed_by=person,
        )
    with pytest.raises(ContactConflictError):
        await contacts.delete(entry.id, expected_version=1, changed_by=person)
    await contacts.delete(entry.id, expected_version=2, changed_by=person)
    assert f"@{domain}" not in {c.pattern for c in await contacts.entries()}

    history = [c for c in await contacts.history(500) if c.pattern == f"@{domain}"]
    assert [(c.action, c.old_level, c.new_level) for c in history] == [
        ("delete", "own", None),
        ("update", "public", "own"),
        ("create", None, "public"),
    ]
    assert {item["pattern"] for item in await contacts.export_by_actor(person)} == {f"@{domain}"}


# ----- the page --------------------------------------------------------------------------


def _customer(number: str, kind: Any = "customer") -> Contact:
    return Contact(
        source_system="mock-crm",
        external_id=number,
        synced_at=datetime.now(UTC),
        name=f"Firma {number}",
        type=kind,
        address=Address(street=None, postal_code=None, city=None, country="DE"),
        vat_id=None,
        default_account=None,
    )


class _Crm:
    """The current CRM, without n8n: a customer and a supplier."""

    def __init__(self) -> None:
        self.known = {"K-1001": _customer("K-1001"), "L-2003": _customer("L-2003", "supplier")}

    async def get_contact(self, _system: str, external_id: str) -> Contact:
        if external_id not in self.known:
            raise NotFoundError(external_id)
        return self.known[external_id]

    async def search_contacts(self, _system: str, _query: str, _limit: int) -> list[Contact]:
        return list(self.known.values())


@pytest.fixture
async def api(
    migrated: Settings, database: Database, service: AuthService, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Api]:
    @asynccontextmanager
    async def open_reader(_settings: Settings) -> AsyncIterator[_Crm]:
        yield _Crm()

    monkeypatch.setattr(customer_directory, "open_reader", open_reader)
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


async def test_only_management_in_support_keeps_the_contacts(api: Api) -> None:
    for user in (
        await api.user("employee", ("support",)),
        await api.user("management", ("finance",)),
    ):
        assert (await user.get("/contacts")).status_code == 403
        assert (await user.get("/contacts/customers?q=Firma")).status_code == 403
        denied = await user.http.post(
            "/api/contacts", json={"pattern": _domain(), "level": "public"}, headers=user.csrf
        )
        assert denied.status_code == 403

    manager = await api.user("management", ("support",))
    customers = (await manager.get("/contacts/customers?q=Firma")).json()
    assert customers == [{"id": "K-1001", "name": "Firma K-1001"}]

    domain = _domain()
    body = {"pattern": f"Anna@{domain}", "level": "own", "customer_id": "K-1001"}
    created = await manager.http.post("/api/contacts", json=body, headers=manager.csrf)
    assert created.status_code == 201
    (entry,) = [e for e in created.json()["entries"] if e["pattern"] == f"anna@{domain}"]
    assert (entry["customer_name"], entry["changed_by_name"]) == ("Firma K-1001", "Test management")
    # Without the CSRF token, nothing changes.
    unsafe = await manager.http.post("/api/contacts", json=body | {"pattern": _domain()})
    assert unsafe.status_code == 403

    for customer, code in (("K-9999", 422), ("L-2003", 422)):
        wrong = await manager.http.put(
            f"/api/contacts/{entry['id']}",
            json={"level": "own", "customer_id": customer, "version": 1},
            headers=manager.csrf,
        )
        assert wrong.status_code == code
    again = await manager.http.post("/api/contacts", json=body, headers=manager.csrf)
    assert again.status_code == 409

    changed = await manager.http.put(
        f"/api/contacts/{entry['id']}",
        json={"level": "blocked", "customer_id": None, "version": 1},
        headers=manager.csrf,
    )
    assert changed.status_code == 200
    stale = await manager.http.delete(
        f"/api/contacts/{entry['id']}?version=1", headers=manager.csrf
    )
    assert stale.status_code == 409
    gone = await manager.http.delete(f"/api/contacts/{entry['id']}?version=2", headers=manager.csrf)
    assert gone.status_code == 200
    history = [h for h in gone.json()["history"] if h["pattern"] == f"anna@{domain}"]
    assert [h["action"] for h in history] == ["delete", "update", "create"]
