"""End-to-end flow of the auth module through the HTTP API (ASGI, without Caddy)."""

import asyncio
import threading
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
from app.auth import passwords
from app.auth.interface import UserInfo
from app.auth.models import User, UserSession
from app.auth.service import TEST_USERS, AuthService
from app.core.db import Database
from app.core.settings import Settings
from tests.integration.fakes import FakeEngine
from tests.integration.helpers import ORIGIN, setup_code

pytestmark = pytest.mark.anyio

EMAIL = "mitarbeiter@beispiel.test"
PASSWORD = "ein-langes-test-passwort"


async def _create(service: AuthService, roles: tuple[str, ...] = ("employee",)) -> str:
    """The user, and the code that setting up their second factor needs."""
    await service.create_user(EMAIL, "Testnutzer", PASSWORD, roles, ("support",))
    return await setup_code(service, EMAIL)


async def _csrf(http: httpx2.AsyncClient) -> dict[str, str]:
    state = (await http.get("/api/auth/session")).json()
    return {"X-CSRF-Token": state["csrf_token"]}


async def _login(http: httpx2.AsyncClient, password: str = PASSWORD) -> httpx2.Response:
    return await http.post("/api/auth/login", json={"email": EMAIL, "password": password})


async def _enroll(http: httpx2.AsyncClient, code: str) -> tuple[str, list[str]]:
    assert (await _login(http)).json() == {"stage": "totp_setup_required"}
    setup = await http.post(
        "/api/auth/totp/setup", json={"setup_code": code}, headers=await _csrf(http)
    )
    secret = setup.json()["secret"]
    confirm = await http.post(
        "/api/auth/totp/confirm", json={"code": pyotp.TOTP(secret).now()}, headers=await _csrf(http)
    )
    assert confirm.status_code == 200
    return secret, confirm.json()["recovery_codes"]


async def test_full_login_flow(client: httpx2.AsyncClient, service: AuthService) -> None:
    code = await _create(service)
    secret, codes = await _enroll(client, code)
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
    code = await _create(service)
    await _login(client)
    pre_auth = client.cookies.get("__Host-ba_session")
    setup = await client.post(
        "/api/auth/totp/setup", json={"setup_code": code}, headers=await _csrf(client)
    )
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


async def test_wrong_passwords_from_one_address_do_not_lock_out_the_person(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    """Decision 0044: an account closes for the address that guesses, not for its owner."""
    await _create(service)
    app = _limited_app(migrated, database, free_failures=100)
    async with (
        app.router.lifespan_context(app),
        _from(app, "203.0.113.7") as guesser,
        _from(app, "198.51.100.1") as person,
    ):
        for _ in range(12):
            assert (await _login(guesser, password="falsch-falsch")).status_code == 401
        # Closed for the guesser, even with the right password, and it looks like any failure.
        right = await _login(guesser)
        unknown = await guesser.post(
            "/api/auth/login", json={"email": "x@beispiel.test", "password": PASSWORD}
        )
        assert (right.status_code, right.json()) == (401, unknown.json())
        assert (await _login(person)).json() == {"stage": "totp_setup_required"}


async def test_very_many_failures_from_many_addresses_still_lock_the_account(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    await _create(service)
    settings = migrated.model_copy(update={"login_account_max_failures": 6})
    app = create_app(settings=settings, database=database, engine=lambda _settings: FakeEngine())
    async with app.router.lifespan_context(app):
        for n in range(6):
            async with _from(app, f"203.0.113.{n + 1}") as guesser:
                assert (await _login(guesser, password="falsch-falsch")).status_code == 401
        async with _from(app, "198.51.100.1") as person:
            assert (await _login(person)).status_code == 401


async def test_no_row_stays_locked_while_a_password_is_checked(
    database: Database, service: AuthService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Parallel logins take the same time whether the account exists or not."""
    await _create(service)
    started, go_on = threading.Event(), threading.Event()
    real = passwords.verify_password

    def slow(password: str, stored: str) -> tuple[bool, str | None]:
        started.set()
        go_on.wait(5)
        return real(password, stored)

    monkeypatch.setattr(passwords, "verify_password", slow)
    login = asyncio.create_task(service.authenticate(EMAIL, PASSWORD))
    assert await asyncio.to_thread(started.wait, 5)
    try:
        async with database.transaction() as s:
            row = select(User.id).where(User.email == EMAIL).with_for_update(nowait=True)
            assert await s.scalar(row) is not None
    finally:
        go_on.set()
    assert (await login).session.stage == "totp_setup_required"


async def test_a_burst_of_parallel_logins_does_not_pass_the_limit(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    """Review M9: without the cap on parallel checks, all of them would be checked."""
    await _create(service)
    app = _limited_app(migrated, database, free_failures=2)
    async with app.router.lifespan_context(app), _from(app, "203.0.113.11") as guesser:
        burst = [_login(guesser, password=f"falsch-{n}") for n in range(8)]
        statuses = [response.status_code for response in await asyncio.gather(*burst)]
    assert set(statuses) == {401, 429}
    # At most the free failures and one more reach the password check.
    assert statuses.count(401) <= 3


async def test_wrong_codes_count_for_the_address_and_a_complete_login_resets_it(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    code = await _create(service)
    app = _limited_app(migrated, database, free_failures=1)
    async with app.router.lifespan_context(app), _from(app, "203.0.113.9") as http:
        secret, _ = await _enroll(http, code)
        await http.post("/api/auth/logout", headers=await _csrf(http))
        assert (await _login(http)).json() == {"stage": "totp_required"}
        wrong = {"code": "000000"}
        first = await http.post("/api/auth/totp/verify", json=wrong, headers=await _csrf(http))
        second = await http.post("/api/auth/totp/verify", json=wrong, headers=await _csrf(http))
        third = await http.post("/api/auth/totp/verify", json=wrong, headers=await _csrf(http))
        assert [first.status_code, second.status_code, third.status_code] == [401, 401, 429]

        await asyncio.sleep(1.1)
        # The next time step: the current one was used during setup.
        right = {"code": pyotp.TOTP(secret).at(time.time() + 30)}
        verified = await http.post("/api/auth/totp/verify", json=right, headers=await _csrf(http))
        assert verified.json() == {"stage": "authenticated"}
        # The complete login reset the address: one more failure is free again.
        await http.post("/api/auth/logout", headers=await _csrf(http))
        assert (await _login(http, password="falsch-falsch")).status_code == 401
        assert (await _login(http)).status_code == 200


async def _begin_setup(http: httpx2.AsyncClient, code: str) -> httpx2.Response:
    return await http.post(
        "/api/auth/totp/setup", json={"setup_code": code}, headers=await _csrf(http)
    )


async def test_the_password_alone_does_not_set_up_the_second_factor(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    """Setup code (milestone 9): without it, no secret; a wrong one counts like a wrong code."""
    code = await _create(service)
    assert (await _login(client)).json() == {"stage": "totp_setup_required"}
    missing = await client.post("/api/auth/totp/setup", json={}, headers=await _csrf(client))
    wrong = await _begin_setup(client, "AAAA-BBBB-CCCC-DDDD")
    assert (missing.status_code, wrong.status_code) == (422, 401)
    assert wrong.json()["detail"] == "Einrichtungscode ungültig oder abgelaufen."
    assert "secret" not in wrong.text
    # Lower case and spaces are fine, as with recovery codes.
    assert (await _begin_setup(client, code.lower().replace("-", " "))).status_code == 200


async def test_wrong_setup_codes_lock_the_account(
    client: httpx2.AsyncClient, service: AuthService, database: Database
) -> None:
    await _create(service)
    await _login(client)
    for _ in range(5):
        assert (await _begin_setup(client, "AAAA-BBBB-CCCC-DDDD")).status_code == 401
    async with database.transaction() as s:
        locked_until = await s.scalar(select(User.locked_until).where(User.email == EMAIL))
    assert locked_until is not None
    assert locked_until > datetime.now(UTC)
    # The pre-auth session is gone, and the locked account cannot log in, not even with the
    # right password.
    assert (await client.get("/api/auth/session")).json()["stage"] == "anonymous"
    assert (await _login(client)).status_code == 401


async def test_an_expired_setup_code_is_refused(
    client: httpx2.AsyncClient, service: AuthService, database: Database
) -> None:
    code = await _create(service)
    async with database.transaction() as s:
        await s.execute(
            update(User)
            .where(User.email == EMAIL)
            .values(setup_code_expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    await _login(client)
    assert (await _begin_setup(client, code)).status_code == 401
    # A new code from the CLI's path works, and the old one stays invalid.
    new_code = await setup_code(service, EMAIL)
    assert (await _begin_setup(client, code)).status_code == 401
    assert (await _begin_setup(client, new_code)).status_code == 200


async def test_the_setup_code_is_used_up_and_a_reset_needs_a_new_one(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    code = await _create(service)
    await _enroll(client, code)
    # Set up already: no new code.
    assert await service.issue_setup_code(EMAIL) is None
    assert await service.reset_second_factor(EMAIL)
    assert (await _login(client)).json() == {"stage": "totp_setup_required"}
    assert (await _begin_setup(client, code)).status_code == 401
    assert (await _begin_setup(client, await setup_code(service, EMAIL))).status_code == 200


async def _confirm(http: httpx2.AsyncClient, secret: str) -> httpx2.Response:
    code = {"code": pyotp.TOTP(secret).now()}
    return await http.post("/api/auth/totp/confirm", json=code, headers=await _csrf(http))


async def test_a_new_setup_code_ends_a_setup_begun_with_the_old_one(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    """Review M9: whoever kept the secret of an old setup cannot finish it later."""
    code = await _create(service)
    await _login(client)
    secret = (await _begin_setup(client, code)).json()["secret"]
    await setup_code(service, EMAIL)
    assert (await _confirm(client, secret)).status_code == 409


async def test_an_expired_setup_code_ends_a_begun_setup(
    client: httpx2.AsyncClient, service: AuthService, database: Database
) -> None:
    code = await _create(service)
    await _login(client)
    secret = (await _begin_setup(client, code)).json()["secret"]
    async with database.transaction() as s:
        await s.execute(
            update(User)
            .where(User.email == EMAIL)
            .values(setup_code_expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert (await _confirm(client, secret)).status_code == 409


async def test_seeded_test_users_get_the_password_as_setup_code(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    """Only outside production; at every start again for test users without a second factor."""
    await service.seed_test_users(PASSWORD)
    await service.seed_test_users(PASSWORD)
    email = TEST_USERS[0][0]
    login = await client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert login.json() == {"stage": "totp_setup_required"}
    assert (await _begin_setup(client, PASSWORD)).status_code == 200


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
    await _enroll(client, await _create(service))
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
    code = await _create(service, roles=("employee",))
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as http,
    ):
        await _enroll(http, code)
        assert (await http.get("/api/test/management-only")).status_code == 403


async def test_second_factor_failures_lock_the_account(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    await _enroll(client, await _create(service))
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


async def test_a_person_changes_the_own_password_and_the_other_sessions_end(
    migrated: Settings, database: Database, service: AuthService
) -> None:
    """The own password (11.12.2026): the current one confirms it; other sessions end."""
    app = create_app(settings=migrated, database=database, engine=lambda _settings: FakeEngine())
    async with app.router.lifespan_context(app):
        here, there = _from(app, "192.0.2.10"), _from(app, "192.0.2.11")
        try:
            secret, _ = await _enroll(here, await _create(service))
            await _login(there)
            second = await there.post(
                "/api/auth/totp/verify",
                json={"code": pyotp.TOTP(secret).at(time.time() + 30)},
                headers=await _csrf(there),
            )
            assert second.json() == {"stage": "authenticated"}

            async def change(current: str, new: str, *, csrf: bool = True) -> httpx2.Response:
                headers = await _csrf(here) if csrf else {}
                body = {"current_password": current, "new_password": new}
                return await here.post("/api/auth/password", json=body, headers=headers)

            new = "ein-ganz-neues-passwort"
            assert (await change(PASSWORD, new, csrf=False)).status_code == 403
            wrong = await change("falsch-falsch", new)
            assert (wrong.status_code, wrong.json()["detail"]) == (
                401,
                "Das bisherige Passwort stimmt nicht.",
            )
            async with database.transaction() as s:
                user = await s.scalar(select(User).where(User.email == EMAIL))
                assert user is not None
                assert user.failed_login_count == 1
            short = await change(PASSWORD, "zu-kurz")
            assert (short.status_code, "12 bis 128" in short.json()["detail"]) == (422, True)
            same = await change(PASSWORD, PASSWORD)
            assert (same.status_code, "unterscheiden" in same.json()["detail"]) == (422, True)

            assert (await change(PASSWORD, new)).status_code == 204
            # This session stays, the other one ends.
            assert (await here.get("/api/auth/session")).json()["stage"] == "authenticated"
            assert (await there.get("/api/auth/session")).json()["stage"] == "anonymous"
            assert (await _login(there)).status_code == 401
            assert (await _login(there, password=new)).json() == {"stage": "totp_required"}
        finally:
            await here.aclose()
            await there.aclose()


async def test_wrong_current_passwords_lock_the_account_like_logins(
    client: httpx2.AsyncClient, service: AuthService
) -> None:
    await _enroll(client, await _create(service))
    body = {"current_password": "falsch-falsch", "new_password": "ein-ganz-neues-passwort"}
    for _ in range(5):
        response = await client.post("/api/auth/password", json=body, headers=await _csrf(client))
        assert response.status_code == 401
    # Locked: now even the right current password is refused, as a login would be.
    right = {**body, "current_password": PASSWORD}
    locked = await client.post("/api/auth/password", json=right, headers=await _csrf(client))
    assert locked.status_code == 401
