"""n8n-connect end to end (decision 0053): import, publish and unpublish with the real n8n CLI.

The Jira template is rendered as the app renders it, with an example site. Nothing calls Jira:
an empty request is refused by the pipeline before any system is called.
"""

import os
import time
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from app.connectors.catalog import TEMPLATES

N8N_INTERNAL_URL = os.environ.get("E2E_N8N_INTERNAL_URL", "http://n8n:5678")
CONNECT_URL = os.environ.get("E2E_N8N_CONNECT_URL", "http://n8n-connect:5679")
SECRETS = Path(os.environ.get("APP_SECRETS_DIR", "/run/secrets"))
PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"
JIRA = TEMPLATES["jira"]
WAIT_SECONDS = 60


@pytest.fixture(scope="module")
def connect() -> Iterator[httpx2.Client]:
    token = (SECRETS / "n8n_connect_token").read_text(encoding="utf-8").strip()
    with httpx2.Client(base_url=CONNECT_URL, headers={"X-Connect-Token": token}, timeout=200) as c:
        yield c


@pytest.fixture(scope="module")
def webhooks() -> Iterator[httpx2.Client]:
    token = (SECRETS / "n8n_webhook_token").read_text(encoding="utf-8").strip()
    with httpx2.Client(
        base_url=f"{N8N_INTERNAL_URL}/webhook/", headers={"X-Pipeline-Token": token}, timeout=30
    ) as client:
        yield client


def _wait_for(webhooks: httpx2.Client, path: str, status: int) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while (response := webhooks.post(path, json={})).status_code != status:
        assert time.monotonic() < deadline, f"{path}: {response.status_code}, expected {status}"
        time.sleep(1)


def test_the_helper_refuses_strangers_and_the_repos_ids(connect: httpx2.Client) -> None:
    assert connect.get("/health").status_code == 200
    stranger = httpx2.post(f"{CONNECT_URL}/publish", json={"ids": ["ConnJiraRead0001"]}, timeout=30)
    assert stranger.status_code == 401
    repo_credential = {
        "id": "PipelineToken001",
        "name": "pipeline-token",
        "type": "httpHeaderAuth",
        "data": {"name": "X-Pipeline-Token", "value": "fremd"},
    }
    assert connect.post("/import", json={"credentials": [repo_credential]}).status_code == 400
    assert connect.post("/publish", json={"ids": ["JiraRead00000001"]}).status_code == 400


def test_a_jira_template_is_imported_published_and_taken_offline(
    connect: httpx2.Client, webhooks: httpx2.Client
) -> None:
    if webhooks.post("jira/read", json={}).status_code != 404:
        pytest.skip("Jira is connected through JIRA_SITE_URL here; a second connection would clash")
    site = "https://beispiel.atlassian.net"
    values = JIRA.check_values({"email": "e2e@beispiel.test", "api_token": "kein-echtes-token"})
    workflows = JIRA.render(site, PIPELINES)
    body = {"credentials": [JIRA.credential(site, values)], "workflows": workflows}
    assert connect.post("/import", json=body).status_code == 200
    assert connect.post("/publish", json={"ids": JIRA.workflow_ids()}).status_code == 200
    try:
        # The pipeline answers an empty request with 400 without calling Jira.
        for path in ("jira/read", "jira/write"):
            _wait_for(webhooks, path, 400)
            assert webhooks.post(path, json={}).json() == {"error": "invalid_request"}
    finally:
        assert connect.post("/unpublish", json={"ids": JIRA.workflow_ids()}).status_code == 200
        cleared = {"credentials": [JIRA.cleared_credential()]}
        assert connect.post("/import", json=cleared).status_code == 200
    _wait_for(webhooks, "jira/read", 404)
