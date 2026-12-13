"""The knowledge page (decision 0047): documents by rights, articles with history, the API."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api.interface import create_app
from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.service import AuthService
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.interface import (
    ARTICLE_SOURCE,
    AccessTags,
    ArticleConflictError,
    ArticleForbiddenError,
    ArticleNotFoundError,
    ArticleRecords,
    ArticleSource,
    Editor,
    FileSource,
    InvalidArticleError,
    KnowledgeService,
    Reader,
)
from app.privacy.interface import PrivacyService
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.test_dashboard_api import PASSWORD, Api, User

pytestmark = pytest.mark.anyio

DATA = Path(__file__).resolve().parents[3] / "data" / "knowledge"
SUPPORT = AccessTags(public=False, roles=("employee", "management"), areas=("support",))
PUBLIC = AccessTags(public=True, roles=(), areas=())


def _editor(roles: tuple[str, ...], areas: tuple[str, ...]) -> Editor:
    return Editor(user_id=uuid.uuid4(), roles=roles, areas=areas)


MANAGEMENT = _editor(("management",), ("support", "finance"))
EMPLOYEE = _editor(("employee",), ("support",))
ACCOUNTING = _editor(("accounting",), ("finance",))
CALLER = Reader(roles=(), areas=(), external=True)


class World:
    def __init__(self, database: Database, migrated: Settings) -> None:
        self.knowledge = KnowledgeService(database, migrated, None)
        self.articles = ArticleRecords(database, migrated)
        self.source = ArticleSource(database)

    async def titles(self, reader: Reader, source: str | None = None) -> set[str]:
        return {d.title for d in await self.knowledge.documents(reader, source=source)}

    async def index(self, article_id: uuid.UUID) -> None:
        await self.knowledge.refresh(self.source, str(article_id))


@pytest.fixture
def world(database: Database, migrated: Settings) -> World:
    return World(database, migrated)


# ----- articles ------------------------------------------------------------------------


async def test_an_article_is_indexed_at_once_and_changed_by_its_area(world: World) -> None:
    created = await world.articles.create(
        MANAGEMENT, "Toner LT20", "# Wechsel\n\nDer Toner LT20 hält 3000 Seiten.", SUPPORT
    )
    assert created.version == 1
    await world.index(created.id)
    assert await world.titles(EMPLOYEE.reader) == {"Toner LT20"}
    assert await world.titles(ACCOUNTING.reader) == set()
    assert await world.titles(CALLER) == set()
    hits = await world.knowledge.search("Toner 3000 Seiten", EMPLOYEE.reader)
    assert [(h.source, h.title) for h in hits] == [(ARTICLE_SOURCE, "Toner LT20")]

    edited = await world.articles.edit(
        EMPLOYEE, created.id, "Toner LT20", "Der Toner LT20 hält 4000 Seiten.", 1
    )
    await world.index(edited.id)
    assert edited.version == 2
    assert (await world.knowledge.search("4000 Seiten", EMPLOYEE.reader))[0].title == "Toner LT20"
    # Someone else saved meanwhile.
    with pytest.raises(ArticleConflictError):
        await world.articles.edit(EMPLOYEE, created.id, "Alt", "Alter Stand", 1)
    # Who does not see it gets the same answer as for a missing article.
    with pytest.raises(ArticleNotFoundError):
        await world.articles.edit(ACCOUNTING, created.id, "x", "y", 2)
    with pytest.raises(ArticleNotFoundError):
        await world.articles.edit(EMPLOYEE, uuid.uuid4(), "x", "y", 1)


async def test_rights_new_articles_and_archiving_are_for_management(world: World) -> None:
    with pytest.raises(ArticleForbiddenError):
        await world.articles.create(EMPLOYEE, "Neu", "Text", SUPPORT)
    public = await world.articles.create(MANAGEMENT, "Öffnungszeiten", "Mo bis Fr", PUBLIC)
    with pytest.raises(ArticleForbiddenError):
        await world.articles.edit(EMPLOYEE, public.id, "Öffnungszeiten", "Sa auch", 1)
    with pytest.raises(ArticleForbiddenError):
        await world.articles.change_access(EMPLOYEE, public.id, SUPPORT, 1)
    with pytest.raises(ArticleForbiddenError):
        await world.articles.archive(EMPLOYEE, public.id, 1)

    # Management may not lock itself out.
    employees_only = AccessTags(public=False, roles=("employee",), areas=("support",))
    with pytest.raises(InvalidArticleError, match="selbst nicht mehr sehen"):
        await world.articles.change_access(MANAGEMENT, public.id, employees_only, 1)

    changed = await world.articles.change_access(MANAGEMENT, public.id, SUPPORT, 1)
    await world.index(changed.id)
    assert await world.titles(CALLER) == set()
    assert await world.titles(EMPLOYEE.reader) == {"Öffnungszeiten"}

    await world.articles.archive(MANAGEMENT, public.id, 2)
    await world.index(public.id)
    assert await world.titles(EMPLOYEE.reader) == set()
    with pytest.raises(ArticleNotFoundError):
        await world.articles.get(public.id, MANAGEMENT.reader)


async def test_the_history_keeps_every_state_and_going_back_adds_one(
    world: World, database: Database
) -> None:
    created = await world.articles.create(MANAGEMENT, "Kulanz", "Bis 30 Tage", SUPPORT)
    await world.articles.edit(EMPLOYEE, created.id, "Kulanz", "Bis 14 Tage", 1)
    reverted = await world.articles.revert(EMPLOYEE, created.id, 1, 2)
    assert (reverted.version, reverted.text) == (3, "Bis 30 Tage")
    history = await world.articles.history(created.id, EMPLOYEE.reader)
    assert [(c.version, c.action, c.text) for c in history] == [
        (3, "revert", "Bis 30 Tage"),
        (2, "edit", "Bis 14 Tage"),
        (1, "create", "Bis 30 Tage"),
    ]
    assert {c.changed_by for c in history} == {MANAGEMENT.user_id, EMPLOYEE.user_id}
    with pytest.raises(ArticleNotFoundError):
        await world.articles.history(created.id, ACCOUNTING.reader)
    for statement in (
        "UPDATE knowledge.article_versions SET text = 'x'",
        "DELETE FROM knowledge.article_versions",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with database.transaction() as s:
                await s.execute(text(statement))


async def test_versions_keep_the_rights_they_had(world: World) -> None:
    """Opening an article shows its new readers what it says from then on, not what it said."""
    internal = AccessTags(public=False, roles=("management",), areas=("support",))
    created = await world.articles.create(MANAGEMENT, "Preise", "Intern: 12 %", internal)
    await world.articles.edit(MANAGEMENT, created.id, "Preise", "Auf Anfrage", 1)
    await world.articles.change_access(MANAGEMENT, created.id, SUPPORT, 2)
    seen = await world.articles.history(created.id, EMPLOYEE.reader)
    assert [(c.version, c.text) for c in seen] == [(3, "Auf Anfrage")]
    with pytest.raises(ArticleNotFoundError):
        await world.articles.revert(EMPLOYEE, created.id, 1, 3)
    assert len(await world.articles.history(created.id, MANAGEMENT.reader)) == 3


async def test_the_source_follows_new_changed_and_archived_articles(world: World) -> None:
    """The background run finds what the immediate indexing may have missed."""
    first = await world.articles.create(MANAGEMENT, "Eins", "Erster Text", SUPPORT)
    second = await world.articles.create(MANAGEMENT, "Zwei", "Zweiter Text", SUPPORT)
    report = await world.knowledge.sync(world.source)
    assert (report.updated, report.deleted) == (2, 0)
    await world.articles.edit(EMPLOYEE, first.id, "Eins", "Neuer Text", 1)
    await world.articles.archive(MANAGEMENT, second.id, 1)
    report = await world.knowledge.sync(world.source)
    assert (report.updated, report.deleted) == (1, 1)
    assert await world.titles(EMPLOYEE.reader) == {"Eins"}
    assert await world.source.fetch("kein-artikel") is None


# ----- documents of all sources --------------------------------------------------------


async def test_list_view_and_overview_follow_the_rights_in_the_query(world: World) -> None:
    await world.knowledge.sync(FileSource(DATA, 5_000_000))
    article = await world.articles.create(MANAGEMENT, "Nur Leitung", "Geheim", SUPPORT)
    await world.articles.change_access(
        MANAGEMENT,
        article.id,
        AccessTags(public=False, roles=("management",), areas=("support",)),
        1,
    )
    await world.index(article.id)

    employee = await world.titles(EMPLOYEE.reader)
    assert "rueckgabe und reklamation" in employee
    assert "kulanzregeln" in employee
    assert not {"zahlungsbedingungen intern", "Nur Leitung"} & employee
    assert all(d.access.public for d in await world.knowledge.documents(CALLER)), (
        "callers see public documents only"
    )

    found = await world.knowledge.documents(EMPLOYEE.reader, query="Rückgabe")
    assert "rueckgabe und reklamation" in {d.title for d in found}
    view = await world.knowledge.document(
        EMPLOYEE.reader, "files", "oeffentlich/rueckgabe-und-reklamation.md"
    )
    assert view is not None
    assert any("14 Tagen" in s.content for s in view.sections)
    assert await world.knowledge.document(EMPLOYEE.reader, ARTICLE_SOURCE, str(article.id)) is None
    assert (
        await world.knowledge.document(ACCOUNTING.reader, "files", "support/kulanzregeln.pdf")
        is None
    )

    management = await world.knowledge.overview(MANAGEMENT.reader)
    caller = await world.knowledge.overview(CALLER)
    assert management.management_only >= 1
    assert caller.total == caller.public > 0
    assert (caller.support, caller.finance, caller.management_only) == (0, 0, 0)


async def test_the_export_contains_the_saved_states_of_a_person(
    world: World, database: Database, migrated: Settings, service: AuthService
) -> None:
    email = f"{uuid.uuid4().hex}@beispiel.test"
    user_id = await service.create_user(email, "Test", PASSWORD, ("management",), ("support",))
    editor = Editor(user_id=user_id, roles=("management",), areas=("support",))
    created = await world.articles.create(editor, "Export", "Text", SUPPORT)
    privacy = PrivacyService(
        database, service, AuditService(database), ApprovalService(database, migrated)
    )
    exported = await privacy.export_person(email)
    assert exported is not None
    changes: Any = exported["knowledge_article_changes"]
    assert [(c["article_id"], c["action"]) for c in changes] == [(str(created.id), "create")]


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


async def test_the_page_shows_and_changes_articles_by_rights(api: Api) -> None:
    management = await api.user("management", ("support", "finance"))
    employee = await api.user("employee", ("support",))
    accounting = await api.user("accounting", ("finance",))

    async def post(user: User, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        response = await user.http.post(f"/api/knowledge{path}", json=body, headers=user.csrf)
        return response.status_code, response.json() if response.content else {}

    support = {"public": False, "roles": ["employee", "management"], "areas": ["support"]}
    status, _ = await post(employee, "/articles", {"title": "X", "text": "Y", **support})
    assert status == 403
    body = {"title": "Eskalation", "text": "# Stufen\n\nErst Support, dann Leitung.", **support}
    status, created = await post(management, "/articles", body)
    assert status == 200
    article_id = created["id"]
    assert (created["version"], created["may_manage"]) == (1, True)

    listed = (await employee.get("/knowledge/documents?source=articles")).json()
    assert [(d["title"], d["editable"]) for d in listed["documents"]] == [("Eskalation", True)]
    assert listed["may_create"] is False
    assert (await accounting.get("/knowledge/documents?source=articles")).json()["documents"] == []
    not_visible = await accounting.get(f"/knowledge/documents/articles/{article_id}")
    assert not_visible.status_code == 404
    # A link from a chat may lead here: the text names both reasons without saying which.
    assert "nicht mehr verfügbar, oder dir fehlt die Berechtigung" in not_visible.json()["detail"]

    change = {"title": "Eskalation", "text": "Erst Support.", "expected_version": 1}
    status, edited = await post(employee, f"/articles/{article_id}", change)
    assert (status, edited["version"], edited["may_manage"]) == (200, 2, False)
    assert [h["action"] for h in edited["history"]] == ["edit", "create"]
    status, _ = await post(employee, f"/articles/{article_id}", change)
    assert status == 409
    status, refused = await post(
        management, f"/articles/{article_id}", {"title": "", "text": "x", "expected_version": 2}
    )
    assert (status, refused["detail"]) == (422, "Titel: eine Zeile mit 1 bis 300 Zeichen.")
    hidden = {"title": "Eskalation", "text": "Erst\u200b Support.", "expected_version": 2}
    status, refused = await post(employee, f"/articles/{article_id}", hidden)
    expected = "Text: unsichtbares Zeichen U+200B an Stelle 5. Bitte entfernen."
    assert (status, refused["detail"]) == (422, expected)

    detail = (await employee.get(f"/knowledge/documents/articles/{article_id}")).json()
    assert detail["article"]["text"] == "Erst Support."
    assert detail["document"]["editable"] is True
    assert detail["sections"][0]["content"] == "Erst Support."

    status, _ = await post(employee, f"/articles/{article_id}/archive", {"expected_version": 2})
    assert status == 403
    status, _ = await post(management, f"/articles/{article_id}/archive", {"expected_version": 2})
    assert status == 204
    assert (await employee.get(f"/knowledge/documents/articles/{article_id}")).status_code == 404
    no_csrf = await management.http.post(
        "/api/knowledge/articles",
        json={"title": "X", "text": "Y", "public": True, "roles": [], "areas": []},
    )
    assert no_csrf.status_code == 403


# ----- mail templates (decision 0060) -------------------------------------------------------


async def test_mail_templates_are_articles_of_their_own_kind(world: World) -> None:
    template = await world.articles.create(
        MANAGEMENT,
        "Lieferverzug",
        "Guten Tag {Name},\n\nIhre Bestellung {Bestellnummer} kommt später.",
        SUPPORT,
        "mail_template",
    )
    article = await world.articles.create(MANAGEMENT, "Toner LT20", "Hält 3000 Seiten.", SUPPORT)
    assert (template.kind, article.kind) == ("mail_template", "article")
    for created in (template, article):
        await world.index(created.id)
    # The agent finds a template by the prefix of its title.
    assert await world.titles(EMPLOYEE.reader) == {"Mailvorlage: Lieferverzug", "Toner LT20"}
    hits = await world.knowledge.search("Mailvorlage Lieferverzug", EMPLOYEE.reader)
    assert hits[0].title == "Mailvorlage: Lieferverzug"
    # The form lists only templates, and only those the reader may see.
    assert [t.title for t in await world.articles.templates(EMPLOYEE.reader)] == ["Lieferverzug"]
    assert await world.articles.templates(ACCOUNTING.reader) == []
    assert await world.articles.templates(CALLER) == []
    # Edited like any article of the area (your choice).
    edited = await world.articles.edit(EMPLOYEE, template.id, "Lieferverzug", "Neu {Name}.", 1)
    assert (edited.kind, edited.version) == ("mail_template", 2)
