"""Real path: browser-like HTTPS through Caddy to the API, including TOTP setup."""

import os
import secrets
import ssl
import time
import uuid
from collections.abc import Iterator

import httpx2
import pyotp
import pytest

from tests.e2e.support import run_cli, setup_code_from

BASE_URL = os.environ.get("E2E_BASE_URL", "https://localhost:8443")
CA_FILE = os.environ.get("E2E_CA_FILE", "")


def _cli(*args: str, stdin: str | None = None) -> str:
    return run_cli("app.auth.cli", *args, stdin=stdin)


def _client() -> httpx2.Client:
    return httpx2.Client(
        base_url=BASE_URL,
        verify=ssl.create_default_context(cafile=CA_FILE),
        headers={"Origin": BASE_URL},
    )


def _csrf(http: httpx2.Client) -> dict[str, str]:
    return {"X-CSRF-Token": http.get("/api/auth/session").json()["csrf_token"]}


@pytest.fixture
def e2e_user() -> Iterator[tuple[str, str, str]]:
    """Email, password and the setup code that create-user printed."""
    email = f"e2e-{uuid.uuid4().hex[:12]}@beispiel.test"
    password = secrets.token_urlsafe(18)
    output = _cli(
        "create-user",
        "--email",
        email,
        "--name",
        "E2E-Testnutzer",
        "--role",
        "employee",
        "--area",
        "support",
        "--password-stdin",
        stdin=password,
    )
    yield email, password, setup_code_from(output)
    run_cli("app.privacy.cli", "delete-person", "--email", email, "--yes")


def test_web_ui_is_served_with_spa_fallback_and_csp() -> None:
    with _client() as http:
        index = http.get("/")
        assert index.status_code == 200
        assert '<div id="root">' in index.text
        assert "default-src 'self'" in index.headers["content-security-policy"]
        assert '<div id="root">' in http.get("/login/setup").text


def test_web_ui_and_api_share_the_security_headers_without_hsts_locally() -> None:
    """HSTS comes only with the real domain (compose.prod.yml): never for localhost."""
    with _client() as http:
        for response in (http.get("/"), http.get("/api/health/ready")):
            assert response.status_code == 200
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["x-frame-options"] == "DENY"
            assert response.headers["referrer-policy"] == "same-origin"
            assert "strict-transport-security" not in response.headers


def test_requests_have_a_size_limit_before_they_reach_the_api() -> None:
    """Decision 0044: without a login, nobody makes the API read a huge request."""
    with _client() as http:
        small = http.post("/api/auth/login", json={"email": "x@beispiel.test", "password": "x"})
        assert small.status_code == 401
        headers = {"Content-Type": "application/json"}
        huge = http.post("/api/auth/login", content=b"x" * 1_100_000, headers=headers)
        assert huge.status_code == 413


def test_login_with_totp_and_recovery_code(e2e_user: tuple[str, str, str]) -> None:
    email, password, setup_code = e2e_user
    credentials = {"email": email, "password": password}
    with _client() as http:
        login = http.post("/api/auth/login", json=credentials)
        assert login.json() == {"stage": "totp_setup_required"}
        csrf = _csrf(http)
        # Without the code from the CLI, the password alone shows no secret (milestone 9).
        refused = http.post("/api/auth/totp/setup", json={"setup_code": "x"}, headers=csrf)
        assert refused.status_code == 401
        body = {"setup_code": setup_code}
        secret = http.post("/api/auth/totp/setup", json=body, headers=csrf).json()["secret"]
        confirm = http.post(
            "/api/auth/totp/confirm", json={"code": pyotp.TOTP(secret).now()}, headers=csrf
        )
        assert confirm.status_code == 200
        codes = confirm.json()["recovery_codes"]

        session = http.get("/api/auth/session").json()
        assert session["stage"] == "authenticated"
        assert session["user"]["roles"] == ["employee"]

        logout = http.post("/api/auth/logout", headers={"X-CSRF-Token": session["csrf_token"]})
        assert logout.status_code == 204
        http.post("/api/auth/login", json=credentials)
        ok = http.post(
            "/api/auth/totp/verify", json={"recovery_code": codes[0]}, headers=_csrf(http)
        )
        assert ok.json() == {"stage": "authenticated"}

        http.post("/api/auth/logout", headers=_csrf(http))
        http.post("/api/auth/login", json=credentials)
        csrf = _csrf(http)
        reused = http.post("/api/auth/totp/verify", json={"recovery_code": codes[0]}, headers=csrf)
        assert reused.status_code == 401
        next_code = pyotp.TOTP(secret).at(time.time() + 30)
        verified = http.post("/api/auth/totp/verify", json={"code": next_code}, headers=csrf)
        assert verified.status_code == 200
