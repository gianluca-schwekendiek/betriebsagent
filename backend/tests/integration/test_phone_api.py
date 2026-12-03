"""The sipgate webhook (decision 0038): off without a token, the token checked, events answered."""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx2
import pytest

from app.api.interface import create_app
from app.core.db import Database
from app.core.settings import Settings
from tests.integration.fakes import FakeEngine, FakeModel
from tests.integration.helpers import ORIGIN

pytestmark = pytest.mark.anyio

TOKEN = "test-webhook-token-0123456789"
PATH = "/api/phone/sipgate"


def _event(kind: str, session_id: str, **fields: object) -> dict[str, object]:
    session = {"id": session_id, "account_id": "test", "phone_number": "4921100000"}
    if kind == "session_start":
        session |= {"direction": "inbound", "from_phone_number": "4915100000000"}
    return {"type": kind, "session": session, **fields}


@pytest.fixture
async def http(
    migrated: Settings, database: Database, tmp_path: Path
) -> AsyncIterator[httpx2.AsyncClient]:
    settings = migrated.model_copy(update={"phone_secrets_dir": tmp_path})
    app = create_app(
        settings=settings,
        database=database,
        engine=lambda _settings: FakeEngine(),
        model_client=lambda _settings: FakeModel(),
    )
    # No Origin, no cookie: sipgate is no browser.
    transport = httpx2.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=transport, base_url=ORIGIN) as client,
    ):
        yield client


def _token(folder: Path, value: str = TOKEN) -> None:
    (folder / "sipgate_webhook_token").write_text(value + "\n", encoding="utf-8")


async def test_without_a_token_the_endpoint_is_off(http: httpx2.AsyncClient) -> None:
    response = await http.post(PATH, json=_event("session_start", "s1"))
    assert response.status_code == 404


@pytest.mark.parametrize(
    "headers", [{}, {"X-API-TOKEN": "wrong"}, {"X-API-TOKEN": ""}, {"X-API-Key": TOKEN}], ids=str
)
async def test_a_wrong_token_is_refused(
    http: httpx2.AsyncClient, tmp_path: Path, headers: dict[str, str]
) -> None:
    _token(tmp_path)
    response = await http.post(PATH, json=_event("session_start", "s1"), headers=headers)
    assert response.status_code == 401


async def test_a_call_starts_with_the_announcement_without_session_or_csrf(
    http: httpx2.AsyncClient, tmp_path: Path
) -> None:
    _token(tmp_path)
    session_id = str(uuid.uuid4())
    headers = {"X-API-TOKEN": TOKEN}
    response = await http.post(PATH, json=_event("session_start", session_id), headers=headers)
    assert response.status_code == 200
    configure, speak = response.json()
    assert (configure["type"], speak["type"]) == ("configure_transcription", "speak")
    assert speak["session_id"] == session_id
    end = await http.post(PATH, json=_event("session_end", session_id), headers=headers)
    assert (end.status_code, end.content) == (204, b"")


async def test_a_new_token_works_without_a_restart(
    http: httpx2.AsyncClient, tmp_path: Path
) -> None:
    _token(tmp_path, "first-token")
    _token(tmp_path, "second-token")
    event = _event("session_start", str(uuid.uuid4()))
    old = await http.post(PATH, json=event, headers={"X-API-TOKEN": "first-token"})
    new = await http.post(PATH, json=event, headers={"X-API-TOKEN": "second-token"})
    assert (old.status_code, new.status_code) == (401, 200)
    (tmp_path / "sipgate_webhook_token").unlink()
    assert (
        await http.post(PATH, json=event, headers={"X-API-TOKEN": "second-token"})
    ).status_code == 404


@pytest.mark.parametrize(
    "body",
    [b"not json", b"[]", json.dumps({"type": "user_speak"}).encode(), b"\xff\xfe"],
    ids=str,
)
async def test_anything_but_an_event_is_a_bad_request(
    http: httpx2.AsyncClient, tmp_path: Path, body: bytes
) -> None:
    _token(tmp_path)
    response = await http.post(
        PATH, content=body, headers={"X-API-TOKEN": TOKEN, "Content-Type": "application/json"}
    )
    assert response.status_code == 400


async def test_large_bodies_are_refused(http: httpx2.AsyncClient, tmp_path: Path) -> None:
    _token(tmp_path)
    event = _event("user_speak", "s1", text="x" * 70_000)
    response = await http.post(PATH, json=event, headers={"X-API-TOKEN": TOKEN})
    assert response.status_code == 413


async def test_only_post_is_answered(http: httpx2.AsyncClient, tmp_path: Path) -> None:
    _token(tmp_path)
    assert (await http.get(PATH, headers={"X-API-TOKEN": TOKEN})).status_code == 405
