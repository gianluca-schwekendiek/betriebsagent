"""HubSpot connected on the page Pipelines (decision 0055): an admin connects the mock through the
API, the pipeline reads it, and with HubSpot as CRM and ERPNext as ERP an invoice is checked and
booked. Every system has IDs of its own (2003, "Verpackung Testsee KG", L-2003): only the VAT ID
links the supplier."""

import json
import os
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx2
import pytest

from tests import invoice_samples as samples
from tests.e2e.support import STATUS_TIMEOUT_SECONDS, TestUser, own_order

N8N_INTERNAL_URL = os.environ.get("E2E_N8N_INTERNAL_URL", "http://n8n:5678")
SECRETS = Path(os.environ.get("APP_SECRETS_DIR", "/run/secrets"))
TESTDATA = Path(__file__).resolve().parents[3] / "pipelines" / "hubspot" / "testdata"
WAIT_SECONDS = 60
CONNECT_TIMEOUT_SECONDS = 200


@pytest.fixture(scope="module")
def webhooks() -> Iterator[httpx2.Client]:
    token = (SECRETS / "n8n_webhook_token").read_text(encoding="utf-8").strip()
    with httpx2.Client(
        base_url=f"{N8N_INTERNAL_URL}/webhook/", headers={"X-Pipeline-Token": token}, timeout=30
    ) as client:
        yield client


def _send(user: TestUser, method: str, path: str, body: object | None = None) -> Any:
    csrf = user.get("/api/auth/session")["csrf_token"]
    response = user.http.request(
        method, path, json=body, headers={"X-CSRF-Token": csrf}, timeout=CONNECT_TIMEOUT_SECONDS
    )
    response.raise_for_status()
    return response.json()


def _wait_for(webhooks: httpx2.Client, path: str, status: int) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while (response := webhooks.post(path, json={})).status_code != status:
        assert time.monotonic() < deadline, f"{path}: {response.status_code}, expected {status}"
        time.sleep(1)


def _wait_case(user: TestUser, case_id: str, *statuses: str) -> Any:
    deadline = time.monotonic() + STATUS_TIMEOUT_SECONDS
    while (case := user.get(f"/api/cases/{case_id}"))["status"] not in statuses:
        assert time.monotonic() < deadline, f"case stayed {case['status']} ({case['code']})"
        time.sleep(1)
    return case


def _upload(user: TestUser, content: bytes, name: str) -> str:
    csrf = user.get("/api/auth/session")["csrf_token"]
    headers = {
        "X-CSRF-Token": csrf,
        "Content-Type": "application/xml",
        "X-Request-Id": str(uuid.uuid4()),
        "X-File-Name": quote(name),
    }
    created = user.http.post("/api/invoices", content=content, headers=headers)
    assert created.status_code == 201, created.text
    return str(created.json()["case"]["id"])


def test_hubspot_as_crm_with_erpnext_links_the_supplier_by_its_vat_id(
    webhooks: httpx2.Client,
) -> None:
    admin = TestUser()
    admin.create_and_sign_in(role="admin")
    accountant = TestUser()
    accountant.create_and_sign_in(role="accounting", area="finance")
    token = (SECRETS / "mocks_api_token").read_text(encoding="utf-8").strip()
    hubspot = {"system": "hubspot", "site": "http://mocks:8100/hubspot"}
    erpnext = {
        "system": "erpnext",
        "site": "http://mocks:8100/erpnext",
        "values": {"api_key": "mock", "api_secret": token},
    }
    switched: list[tuple[str, str]] = []
    try:
        failed = _send(
            admin, "POST", "/api/pipelines/connections", hubspot | {"values": {"service_key": "x"}}
        )
        assert (failed["status"], failed["code"]) == ("failed", "test_failed")
        body = hubspot | {"values": {"service_key": token}}
        connected = _send(admin, "POST", "/api/pipelines/connections", body)
        assert (connected["status"], connected["code"]) == ("connected", None)
        for case in sorted(TESTDATA.glob("*.json")):
            data = json.loads(case.read_text(encoding="utf-8"))
            response = webhooks.post(f"hubspot/{data['pipeline']}", json=data["request"])
            assert response.status_code == data["status"], case.name
            answer = response.json()
            for item in answer.get("items", []):
                item.pop("synced_at")
            assert answer == data["response"], case.name
        assert _send(admin, "POST", "/api/pipelines/connections", erpnext)["status"] == "connected"

        for key, value, start in (
            ("crm_system", "hubspot", "mock-crm"),
            ("erp_system", "erpnext", "mock-erp"),
        ):
            _send(admin, "POST", f"/api/config/{key}", {"value": value, "expected": start})
            switched.append((key, value))
        number = f"E2E-HUBS-{uuid.uuid4().hex[:6].upper()}"
        content = samples.ubl(own_order(samples.PO_4007, number))
        case_id = _upload(accountant, content, f"rechnung-{number}.xml")
        case = _wait_case(accountant, case_id, "waiting", "needs_human")
        assert case["status"] == "waiting", case["code"]
        details = accountant.get(f"/api/invoices/{case_id}")
        assert (details["issues"], details["proposal"]) == ([], "book")
        # The CRM's supplier, booked on the accounting system's own one (decision 0055).
        assert (details["supplier"]["id"], details["supplier"]["booking_id"]) == ("2003", "L-2003")
        (approval,) = case["approvals"]
        assert approval["proposed_args"]["supplier_id"] == "L-2003"
        assert approval["proposed_args"]["account"] == "6800"
        accountant.post(
            f"/api/approvals/{approval['id']}/decision",
            {"kind": "approve", "fingerprint": approval["fingerprint"]},
        )
        done = _wait_case(accountant, case_id, "completed", "needs_human", "unclear")
        assert done["status"] == "completed", done["code"]
    finally:
        for key, value in reversed(switched):
            _send(admin, "POST", f"/api/config/{key}/reset", {"expected": value})
        for system in ("erpnext", "hubspot"):
            gone = _send(admin, "DELETE", f"/api/pipelines/connections/{system}")
            assert gone["status"] == "disconnected"
    for system in ("hubspot", "erpnext"):
        _wait_for(webhooks, f"{system}/read", 404)
