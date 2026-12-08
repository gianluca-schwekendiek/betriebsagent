"""Lexware Office connected on the page Pipelines (decision 0055): an admin connects the mock
through the API, maps the accounts to categories and switches the accounting system; an invoice is
booked there with its original, and the same number from another file is found as a duplicate."""

import hashlib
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
from sqlalchemy import create_engine, select

from mock_systems.config import MockSettings
from mock_systems.models import LexwareVoucherFile
from tests import invoice_samples as samples
from tests.e2e.support import STATUS_TIMEOUT_SECONDS, TestUser

N8N_INTERNAL_URL = os.environ.get("E2E_N8N_INTERNAL_URL", "http://n8n:5678")
SECRETS = Path(os.environ.get("APP_SECRETS_DIR", "/run/secrets"))
TESTDATA = Path(__file__).resolve().parents[3] / "pipelines" / "lexware" / "testdata"
WAIT_SECONDS = 60
CONNECT_TIMEOUT_SECONDS = 200
# The mock's contact of L-2003 and its categories (pipelines/lexware/README.md).
L_2003 = "3637de31-7561-5fe2-998a-b9b279309108"
CATEGORIES = "6815=a5f3c3a0-6815-4c6e-9d1e-000000006815,6800=a5f3c3a0-6800-4c6e-9d1e-000000006800"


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


def _filed(voucher_id: str) -> list[str]:
    engine = create_engine(MockSettings().database_url())
    try:
        with engine.connect() as connection:
            query = select(LexwareVoucherFile.sha256).where(
                LexwareVoucherFile.voucher_id == voucher_id
            )
            return list(connection.execute(query).scalars())
    finally:
        engine.dispose()


def test_an_invoice_is_booked_in_lexware_with_its_original_and_found_again(
    webhooks: httpx2.Client,
) -> None:
    admin = TestUser()
    admin.create_and_sign_in(role="admin")
    accountant = TestUser()
    accountant.create_and_sign_in(role="accounting", area="finance")
    token = (SECRETS / "mocks_api_token").read_text(encoding="utf-8").strip()
    lexware = {"system": "lexware", "site": "http://mocks:8100/lexware"}
    changed: list[tuple[str, str]] = []
    try:
        failed = _send(
            admin, "POST", "/api/pipelines/connections", lexware | {"values": {"api_key": "x"}}
        )
        assert (failed["status"], failed["code"]) == ("failed", "test_failed")
        body = lexware | {"values": {"api_key": token}}
        connected = _send(admin, "POST", "/api/pipelines/connections", body)
        assert (connected["status"], connected["code"]) == ("connected", None)
        _wait_for(webhooks, "lexware/write", 400)
        for case in sorted(TESTDATA.glob("*.json")):
            data = json.loads(case.read_text(encoding="utf-8"))
            response = webhooks.post(f"lexware/{data['pipeline']}", json=data["request"])
            assert response.status_code == data["status"], case.name
            answer = response.json()
            for item in answer.get("items", []):
                item.pop("synced_at")
            assert answer == data["response"], case.name

        for key, value, start in (
            ("invoice_accounts_lexware", CATEGORIES, ""),
            ("accounting_system", "lexware", "mock-accounting"),
        ):
            _send(admin, "POST", f"/api/config/{key}", {"value": value, "expected": start})
            changed.append((key, value))
        number = f"E2E-LEXW-{uuid.uuid4().hex[:6].upper()}"
        content = samples.ubl(samples.with_number(samples.PO_4007, number))
        case_id = _upload(accountant, content, f"rechnung-{number}.xml")
        case = _wait_case(accountant, case_id, "waiting", "needs_human")
        assert case["status"] == "waiting", case["code"]
        (approval,) = case["approvals"]
        assert (approval["system"], approval["proposed_args"]["supplier_id"]) == ("lexware", L_2003)
        assert approval["proposed_args"]["account"] == "6800"
        accountant.post(
            f"/api/approvals/{approval['id']}/decision",
            {"kind": "approve", "fingerprint": approval["fingerprint"]},
        )
        done = _wait_case(accountant, case_id, "completed", "needs_human", "unclear")
        assert done["status"] == "completed", done["code"]
        voucher_id = done["approvals"][0]["execution"]["external_id"]
        # Booked as approved, with the category of account 6800 and the original file.
        voucher = webhooks.post(
            "lexware/read", json={"object": "document", "op": "get", "params": {"id": voucher_id}}
        ).json()["items"][0]
        assert (voucher["number"], voucher["partner_id"], voucher["gross_total"]) == (
            number,
            L_2003,
            "880.60",
        )
        assert voucher["account"] == "a5f3c3a0-6800-4c6e-9d1e-000000006800"
        assert _filed(voucher_id) == [hashlib.sha256(content).hexdigest()]

        # The same number from another file: only Lexware's list of vouchers knows it.
        other = samples.cii(samples.with_number(samples.PO_4007, number))
        again_id = _upload(accountant, other, f"kopie-{number}.xml")
        again = _wait_case(accountant, again_id, "waiting", "needs_human")
        details = accountant.get(f"/api/invoices/{again_id}")
        assert "duplicate" in [issue["code"] for issue in details["issues"]]
        for pending in again["approvals"]:
            accountant.post(
                f"/api/approvals/{pending['id']}/decision",
                {"kind": "reject", "fingerprint": pending["fingerprint"]},
            )
    finally:
        for key, value in reversed(changed):
            _send(admin, "POST", f"/api/config/{key}/reset", {"expected": value})
        gone = _send(admin, "DELETE", "/api/pipelines/connections/lexware")
        assert gone["status"] == "disconnected"
    for direction in ("read", "write"):
        _wait_for(webhooks, f"lexware/{direction}", 404)
