"""End-to-end flow of the auth module through the HTTP API (ASGI, without Caddy)."""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx2
import pyotp
import pytest
from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy import select, update

from app.api.interface import create_app
from app.api.security import require_roles
from app.auth.interface import UserInfo
from app.auth.models import User, UserSession
from app.auth.service import AuthService
from app.core.db import Database
from app.core.settings import Settings
from tests.integration.fakes import FakeEngine
from tests.integration.helpers import ORIGIN

pytestmark = pytest.mark.anyio

EMAIL = "mitarbeiter@beispiel.test"
PASSWORD = "ein-langes-test-passwort"


async def _create(service: AuthService, roles: tuple[str, ...] = ("employee",)) -> None:
    await service.create_user(EMAIL, "Testnutzer", PASSWORD, roles, ("support",))


async def _csrf(http: httpx2.AsyncClient) -> dict[str, str]:
    state = (await http.get("/api/auth/session")).json()
    return {"X-CSRF-Token": state["csrf_token"]}


async def _login(http: httpx2.AsyncClient, password: str = PASSWORD) -> httpx2.Response:
    return await http.post("/api/auth/login", json={"email": EMAIL, "password": password})


async def _enroll(http: httpx2.AsyncClient) -> tuple[str, list[str]]:
    assert (await _login(http)).json() == {"stage": "totp_setup_required"}
    setup = await http.post("/api/auth/totp/setup", headers=await _csrf(http))
    secret = setup.json()["secret"]
    confirm = await http.post(
        "/api/auth/totp/confirm", json={"code": pyotp.TOTP(secret).now()}, headers=await _csrf(http)
    )
    assert confirm.status_code == 200
    return secret, confirm.json()["recovery_codes"]


async def test_full_login_flow(client: httpx2.AsyncClient, service: AuthService) -> None:
    await _create(service)
    secret, codes = await _enroll(client)
    assert len(codes) == 10

    state = (await client.get("/api/auth/session")).json()
    assert state["stage"] == "authenticated"
    assert state["user"]["roles"] == ["employee"]
    assert state["user"]["areas"] == ["support"]

    assert (await client.post("/api/auth/logout", headers=await _csrf(client))).status_code == 204
    assert (await client.get("/api/auth/session")).json()["stage"] == "anonymous"

    # Second login: TOTP of the next time step (the current one was used during setup).
    await _login(client)
    code = pyotp.TOTP(secret).at(time.time() + 30)
    ok = await client.post(
        "/api/auth/totp/verify", json={"code": code}, headers=await _csrf(client)
    )
    assert ok.json() == {"stage": "authenticated"}

    # Third login with a recovery code; the same code must not work twice.
    await client.post("/api/auth/logout", headers=await _csrf(client))
    await _login(client)
    used = await client.post(
        "/api/auth/totp/verify", json={"recovery_code": codes[0]}, headers=await _csrf(client)
    )
    assert used.status_code == 200
    await client.post("/api/auth/logout", headers=await _csrf(client))
    await _login(client)
    again = await client.post(
        "/api/auth/totp/verify", json={"recovery_code": codes[0]}, headers=await _csrf(client)
    )
    assert again.status_code == 401


async def test_session_id_changes_after_second_factor(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    await _create(service)
    await _login(client)
    pre_auth = client.cookies.get("__Host-ba_session")
    setup = await client.post("/api/auth/totp/setup", headers=await _csrf(client))
    await client.post(
        "/api/auth/totp/confirm",
        json={"code": pyotp.TOTP(setup.json()["secret"]).now()},
        headers=await _csrf(client),
    )
    assert client.cookies.get("__Host-ba_session") not in (None, pre_auth)


async def test_wrong_password_and_lockout(client: httpx2.AsyncClient, service: AuthService) -> None:
    await _create(service)
    for _ in range(5):
        r = await _login(client, password="falsch-falsch")
        assert r.status_code == 401
    locked = await _login(client)
    assert locked.status_code == 401
    unknown = await client.post(
        "/api/auth/login", json={"email": "x@beispiel.test", "password": PASSWORD}
    )
    assert unknown.json() == locked.json()


def _from(app: FastAPI, address: str) -> httpx2.AsyncClient:
    transport = httpx2.ASGITransport(app=app, client=(address, 4711))
    return httpx2.AsyncClient(transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN})


def _limited_app(migrated: Settings, database: Database, free_failures: int) -> FastAPI:
    settings = migrated.model_copy(update={"login_ip_free_failures": free_failures})
    return create_app(settings=settings, database=database, engine=lambda _settings: FakeEngine())


async def test_an_address_with_too_many_failures_waits_without_locking_the_account(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    """Limit per address (milestone 9): while it waits, nothing it sends is checked or counted."""
    await _create(service)
    app = _limited_app(migrated, database, free_failures=2)
    async with (
        app.router.lifespan_context(app),
        _from(app, "203.0.113.7") as guesser,
        _from(app, "198.51.100.1") as person,
    ):
        statuses = [(await _login(guesser, password="falsch-falsch")).status_code for _ in range(3)]
        assert statuses == [401, 401, 401]
        waiting = [await _login(guesser, password="falsch-falsch") for _ in range(5)]
        assert {(r.status_code, r.headers["retry-after"]) for r in waiting} == {(429, "1")}
        assert "Sekunden" in waiting[-1].json()["detail"]
        # 3 of 5 failures reached the account: it is not locked, and another address gets in.
        assert (await _login(person)).json() == {"stage": "totp_setup_required"}


async def test_wrong_codes_count_for_the_address_and_a_complete_login_resets_it(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    await _create(service)
    app = _limited_app(migrated, database, free_failures=1)
    async with app.router.lifespan_context(app), _from(app, "203.0.113.9") as http:
        secret, _ = await _enroll(http)
        await http.post("/api/auth/logout", headers=await _csrf(http))
        assert (await _login(http)).json() == {"stage": "totp_required"}
        wrong = {"code": "000000"}
        first = await http.post("/api/auth/totp/verify", json=wrong, headers=await _csrf(http))
        second = await http.post("/api/auth/totp/verify", json=wrong, headers=await _csrf(http))
        third = await http.post("/api/auth/totp/verify", json=wrong, headers=await _csrf(http))
        assert [first.status_code, second.status_code, third.status_code] == [401, 401, 429]

        await asyncio.sleep(1.1)
        # The next time step: the current one was used during setup.
        code = {"code": pyotp.TOTP(secret).at(time.time() + 30)}
        verified = await http.post("/api/auth/totp/verify", json=code, headers=await _csrf(http))
        assert verified.json() == {"stage": "authenticated"}
        # The complete login reset the address: one more failure is free again.
        await http.post("/api/auth/logout", headers=await _csrf(http))
        assert (await _login(http, password="falsch-falsch")).status_code == 401
        assert (await _login(http)).status_code == 200


async def test_csrf_and_origin_are_enforced(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    await _create(service)
    foreign = await client.post(
        "/api/auth/login",
        json={"email": EMAIL, "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert foreign.status_code == 403
    await _login(client)
    no_token = await client.post("/api/auth/totp/setup")
    assert no_token.status_code == 403


async def test_idle_timeout_ends_session(
    client: httpx2.AsyncClient, service: AuthService, database: Database
) -> None:
    await _create(service)
    await _enroll(client)
    async with database.transaction() as s:
        await s.execute(
            update(UserSession).values(idle_expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert (await client.get("/api/auth/session")).json()["stage"] == "anonymous"


async def test_require_roles(migrated: Settings, database: Database, service: AuthService) -> None:
    app = create_app(settings=migrated, database=database, engine=lambda _settings: FakeEngine())
    router = APIRouter()

    @router.get("/api/test/management-only")
    async def management_only(
        user: Annotated[UserInfo, Depends(require_roles("management"))],
    ) -> dict[str, str]:
        return {"email": user.email}

    app.include_router(router)
    await _create(service, roles=("employee",))
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as http,
    ):
        await _enroll(http)
        assert (await http.get("/api/test/management-only")).status_code == 403


async def test_second_factor_failures_lock_the_account(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    await _create(service)
    await _enroll(client)
    await client.post("/api/auth/logout", headers=await _csrf(client))
    # 2 + 2 + 1 wrong codes over three logins: the account counter reaches 5 and locks.
    for wrong_codes in (2, 2, 1):
        login = await _login(client)
        assert login.json() == {"stage": "totp_required"}
        for _ in range(wrong_codes):
            r = await client.post(
                "/api/auth/totp/verify", json={"code": "000000"}, headers=await _csrf(client)
            )
            assert r.status_code == 401
    locked = await _login(client)
    assert locked.status_code == 401


async def test_export_and_delete_person(service: AuthService, database: Database) -> None:
    await _create(service)
    exported = await service.export_person(EMAIL)
    assert exported is not None
    assert exported["roles"] == ["employee"]
    assert {"user", "roles", "areas", "recovery_codes", "sessions"} <= exported.keys()
    assert "password_hash" not in str(exported)
    assert "totp_secret" not in str(exported)
    assert await service.delete_person(EMAIL) is True
    async with database.transaction() as s:
        assert await s.scalar(select(User.id).where(User.email == EMAIL)) is None
        assert await s.scalar(select(UserSession.id)) is None
