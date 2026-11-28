"""Mock pipelines end to end: webhook -> n8n -> mock systems -> canonical response."""

import json
import os
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest

N8N_INTERNAL_URL = os.environ.get("E2E_N8N_INTERNAL_URL", "http://n8n:5678")
TOKEN_FILE = Path(os.environ.get("APP_SECRETS_DIR", "/run/secrets")) / "n8n_webhook_token"
PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"
CASES = sorted(PIPELINES.glob("mock-*/testdata/*.json"))
PATHS = [
    f"{path.parts[-3]}/{path.stem.removeprefix(f'{path.parts[-3]}-')}"
    for path in sorted(PIPELINES.glob("mock-*/workflows/*.json"))
]
ACTIVATION_TIMEOUT_SECONDS = 60


@pytest.fixture(scope="module")
def http() -> Iterator[httpx2.Client]:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    with httpx2.Client(
        base_url=f"{N8N_INTERNAL_URL}/webhook/", headers={"X-Pipeline-Token": token}, timeout=30
    ) as client:
        # A running n8n activates newly published workflows with a short delay. An empty request
        # reaches no mock system: an active pipeline answers 400, a missing webhook 404.
        deadline = time.monotonic() + ACTIVATION_TIMEOUT_SECONDS
        for path in PATHS:
            while (response := client.post(path, json={})).status_code == 404:
                assert time.monotonic() < deadline, f"pipeline not active: {path}"
                time.sleep(1)
            assert response.status_code == 400, path
        yield client


def _without_synced_at(body: dict[str, Any]) -> dict[str, Any]:
    for item in body.get("items", []):
        assert datetime.fromisoformat(item.pop("synced_at")).utcoffset() == timedelta(0)
    return body


@pytest.mark.parametrize("case", CASES, ids=lambda path: f"{path.parts[-3]}-{path.stem}")
def test_pipeline_matches_testdata(http: httpx2.Client, case: Path) -> None:
    data = json.loads(case.read_text(encoding="utf-8"))
    response = http.post(f"{case.parts[-3]}/{data['pipeline']}", json=data["request"])
    assert response.status_code == data["status"]
    assert _without_synced_at(response.json()) == data["response"]


@pytest.mark.parametrize("path", PATHS)
def test_pipeline_requires_the_token(http: httpx2.Client, path: str) -> None:
    response = http.post(path, json={}, headers={"X-Pipeline-Token": "wrong"})
    assert response.status_code in {401, 403}


def test_ticket_write_operations(http: httpx2.Client) -> None:
    def call(pipeline: str, op: str, params: dict[str, Any]) -> dict[str, Any]:
        body = {"object": "ticket", "op": op, "params": params}
        response = http.post(f"mock-tickets/{pipeline}", json=body)
        assert response.status_code == 200, response.text
        (ticket,) = _without_synced_at(response.json())["items"]
        assert isinstance(ticket, dict)
        return ticket

    # Quotes, braces and expression syntax must arrive unchanged (data, never code).
    text = 'Zeile 1\n"Zitat" {{ 1 + 1 }} ={{ $json }} ä'
    created = call("write", "create", {"subject": text[:7], "description": text, "urgency": "high"})
    ticket_id = created["external_id"]
    assert (created["description"], created["urgency"], created["status"]) == (text, "high", "open")

    commented = call("write", "comment", {"id": ticket_id, "text": text})
    assert [(c["author"], c["text"]) for c in commented["comments"]] == [("business-agent", text)]

    assigned = call(
        "write", "update", {"id": ticket_id, "status": "in_progress", "assignee": "support-1"}
    )
    assert (assigned["status"], assigned["assignee"]) == ("in_progress", "support-1")
    unassigned = call("write", "update", {"id": ticket_id, "assignee": None})
    assert (unassigned["status"], unassigned["assignee"]) == ("in_progress", None)
    assert call("read", "get", {"id": ticket_id}) == unassigned
