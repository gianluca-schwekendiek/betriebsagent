"""n8n through Caddy (editor reachable, webhooks closed) and inside the network (smoke pipeline).

Browsers resolve *.localhost to loopback, the e2e container does not. The Caddy tests therefore
connect to 127.0.0.1 (shared network namespace with Caddy) and send the n8n host name as SNI and
Host header, so Caddy's routing and certificate are still exercised.
"""

import os
import ssl
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2

N8N_URL = os.environ.get("E2E_N8N_URL", "https://n8n.localhost:8443")
N8N_INTERNAL_URL = os.environ.get("E2E_N8N_INTERNAL_URL", "http://n8n:5678")
CA_FILE = os.environ.get("E2E_CA_FILE", "")
TOKEN_FILE = Path(os.environ.get("APP_SECRETS_DIR", "/run/secrets")) / "n8n_webhook_token"
FORBIDDEN = {401, 403}


_N8N = urlsplit(N8N_URL)
_N8N_HOST = _N8N.hostname or "n8n.localhost"
_N8N_PORT = _N8N.port or 443
_VIA_CADDY: dict[str, Any] = {"sni_hostname": _N8N_HOST}


def _caddy() -> httpx2.Client:
    return httpx2.Client(
        base_url=f"https://127.0.0.1:{_N8N_PORT}",
        headers={"Host": f"{_N8N_HOST}:{_N8N_PORT}"},
        verify=ssl.create_default_context(cafile=CA_FILE),
    )


def _token() -> str:
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def test_editor_reachable_through_caddy() -> None:
    with _caddy() as http:
        response = http.get("/", extensions=_VIA_CADDY)
    assert response.status_code == 200
    assert "n8n" in response.text


def test_webhooks_closed_through_caddy() -> None:
    with _caddy() as http:
        for path in ("/webhook/smoke/echo", "/webhook-test/smoke/echo", "/form/x"):
            response = http.post(
                path,
                json={},
                headers={"X-Pipeline-Token": _token()},
                extensions=_VIA_CADDY,
            )
            assert response.status_code == 404, path


def test_smoke_pipeline_with_token() -> None:
    with httpx2.Client(base_url=N8N_INTERNAL_URL) as http:
        response = http.post(
            "/webhook/smoke/echo", json={"ping": 1}, headers={"X-Pipeline-Token": _token()}
        )
    assert response.status_code == 200
    assert response.json() == {"ok": True, "echo": {"ping": 1}}


def test_smoke_pipeline_rejects_missing_or_wrong_token() -> None:
    with httpx2.Client(base_url=N8N_INTERNAL_URL) as http:
        missing = http.post("/webhook/smoke/echo", json={})
        wrong = http.post("/webhook/smoke/echo", json={}, headers={"X-Pipeline-Token": "wrong"})
    assert missing.status_code in FORBIDDEN
    assert wrong.status_code in FORBIDDEN
