"""ERPNext connected on the page Pipelines (decision 0055): an admin connects the mock through the
API, the pipeline reads it, the ERP setting switches to it and an invoice is checked against its
order. The supplier is linked by its VAT ID: ERPNext names it, the CRM numbers it."""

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
TESTDATA = Path(__file__).resolve().parents[3] / "pipelines" / "erpnext" / "testdata"
MOCK_SITE = "http://mocks:8100/erpnext"
WAIT_SECONDS = 60
# Connecting imports, publishes, waits until n8n serves the pipeline and reads a test order.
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


def test_an_admin_connects_erpnext_and_invoices_are_checked_against_its_orders(
    webhooks: httpx2.Client,
) -> None:
    admin = TestUser()
    admin.create_and_sign_in(role="admin")
    accountant = TestUser()
    accountant.create_and_sign_in(role="accounting", area="finance")
    token = (SECRETS / "mocks_api_token").read_text(encoding="utf-8").strip()
    wrong = {
        "system": "erpnext",
        "site": MOCK_SITE,
        "values": {"api_key": "mock", "api_secret": "falsch"},
    }
    switched = False
    try:
        # A wrong secret: the pipeline runs, but the test read fails.
        failed = _send(admin, "POST", "/api/pipelines/connections", wrong)
        assert (failed["status"], failed["code"]) == ("failed", "test_failed")
        body = wrong | {"values": {"api_key": "mock", "api_secret": token}}
        connected = _send(admin, "POST", "/api/pipelines/connections", body)
        assert (connected["status"], connected["code"]) == ("connected", None)
        for case in sorted(TESTDATA.glob("*.json")):
            data = json.loads(case.read_text(encoding="utf-8"))
            response = webhooks.post(f"erpnext/{data['pipeline']}", json=data["request"])
            assert response.status_code == data["status"], case.name
            answer = response.json()
            for item in answer.get("items", []):
                item.pop("synced_at")
            assert answer == data["response"], case.name

        # The ERP setting takes ERPNext now that it is set up (decision 0055).
        _send(admin, "POST", "/api/config/erp_system", {"value": "erpnext", "expected": "mock-erp"})
        switched = True
        number = f"E2E-ERPN-{uuid.uuid4().hex[:6].upper()}"
        content = samples.ubl(own_order(samples.PO_4007, number))
        case_id = _upload(accountant, content, f"rechnung-{number}.xml")
        case = _wait_case(accountant, case_id, "waiting", "needs_human")
        # The order names its supplier "Verpackung Testsee KG", the CRM L-2003: only the VAT ID
        # links them, so a booking proposal proves it.
        assert case["status"] == "waiting", case["code"]
        details = accountant.get(f"/api/invoices/{case_id}")
        assert (details["issues"], details["proposal"]) == ([], "book")
        (approval,) = case["approvals"]
        assert (approval["action"], approval["system"]) == ("book_invoice", "mock-accounting")
        assert approval["proposed_args"]["supplier_id"] == "L-2003"
        accountant.post(
            f"/api/approvals/{approval['id']}/decision",
            {"kind": "approve", "fingerprint": approval["fingerprint"]},
        )
        done = _wait_case(accountant, case_id, "completed", "needs_human", "unclear")
        assert done["status"] == "completed", done["code"]
    finally:
        if switched:
            _send(admin, "POST", "/api/config/erp_system/reset", {"expected": "erpnext"})
        gone = _send(admin, "DELETE", "/api/pipelines/connections/erpnext")
        assert gone["status"] == "disconnected"
    _wait_for(webhooks, "erpnext/read", 404)
