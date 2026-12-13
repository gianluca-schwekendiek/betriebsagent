"""Daily limits (decision 0064): cases of a person, the chat, uploads and article versions. The
limits of mail senders and phone numbers are tested with the mailbox and the calls."""

import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text

from app.api.interface import create_app
from app.approvals.interface import ApprovalService
from app.auth.service import AuthService
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.interface import AccessTags, ArticleLimitReachedError, ArticleRecords, Editor
from app.workflows.interface import CaseService, DailyLimitReachedError
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.test_dashboard_api import Api

pytestmark = pytest.mark.anyio


async def test_a_person_starts_cases_up_to_the_limit_and_a_repeat_never_counts(
    database: Database, migrated: Settings
) -> None:
    cases = CaseService(
        database, ApprovalService(database, migrated), FakeModel(), per_person_day=2
    )
    person, first = uuid.uuid4(), uuid.uuid4()

    async def start(request_id: uuid.UUID, *, limited: bool = True) -> uuid.UUID:
        info = await cases.create(
            user_id=person, request_id=request_id, area="support", text="Frage", limited=limited
        )
        return info.id

    case_id = await start(first)
    await start(uuid.uuid4())
    with pytest.raises(DailyLimitReachedError) as reached:
        await start(uuid.uuid4())
    assert reached.value.kind == "person"
    with pytest.raises(DailyLimitReachedError):
        await cases.check_daily_limit(person)
    # The same request again is the same case; a case without a model never counts.
    assert await start(first) == case_id
    await start(uuid.uuid4(), limited=False)
    # Cases of yesterday no longer count.
    async with database.transaction() as s:
        await s.execute(
            text(
                "UPDATE workflows.cases SET created_at = created_at - interval '1 day'"
                " WHERE requested_by = :person"
            ),
            {"person": person},
        )
    await start(uuid.uuid4())


async def test_article_versions_of_a_person_are_limited_per_day(
    database: Database, migrated: Settings
) -> None:
    articles = ArticleRecords(
        database, migrated.model_copy(update={"article_versions_per_person_day": 2})
    )
    editor = Editor(user_id=uuid.uuid4(), roles=("management",), areas=("support",))
    access = AccessTags(public=True, roles=(), areas=())
    article = await articles.create(editor, "Rückgabe", "Text", access)
    changed = await articles.edit(editor, article.id, "Rückgabe", "Neuer Text", article.version)
    with pytest.raises(ArticleLimitReachedError):
        await articles.edit(editor, article.id, "Rückgabe", "Dritter Text", changed.version)
    # Another person may still save.
    other = Editor(user_id=uuid.uuid4(), roles=("management",), areas=("support",))
    await articles.edit(other, article.id, "Rückgabe", "Dritter Text", changed.version)


@pytest.fixture
async def api(migrated: Settings, database: Database, service: AuthService) -> AsyncIterator[Api]:
    limited = migrated.model_copy(
        update={"agent_requests_per_person_day": 1, "invoice_uploads_per_person_day": 1}
    )
    app = create_app(
        settings=limited,
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: FakeModel(),
    )
    async with app.router.lifespan_context(app):
        result = Api(app, service)
        yield result
        for client in result.clients:
            await client.aclose()


async def test_the_chat_refuses_a_message_over_the_limit_and_stores_nothing(
    api: Api, database: Database
) -> None:
    person = await api.user("employee", ("support",))
    first = await person.http.post(
        "/api/conversations",
        json={"request_id": str(uuid.uuid4()), "text": "Wann kommt die Ware?"},
        headers=person.csrf,
    )
    assert first.status_code == 201
    request_id = str(uuid.uuid4())
    refused = await person.http.post(
        "/api/conversations",
        json={"request_id": request_id, "text": "Und die Rechnung?"},
        headers=person.csrf,
    )
    assert refused.status_code == 429
    assert "Tagesgrenze" in refused.json()["detail"]
    async with database.transaction() as s:
        stored = await s.scalar(
            text("SELECT count(*) FROM channels.messages WHERE text = 'Und die Rechnung?'")
        )
    assert stored == 0
