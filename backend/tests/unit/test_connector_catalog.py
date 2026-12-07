"""Templates of the systems an admin may connect (decision 0053): own IDs, the site, no secrets."""

import json
import re
from pathlib import Path

import pytest

from app.connectors.catalog import PIPELINE_TOKEN_ID, TEMPLATES, InvalidConnectionError

PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"
JIRA = TEMPLATES["jira"]
SITE = "https://beispiel.atlassian.net"
OWN = re.compile(r"^Conn[A-Za-z0-9]{12}$")


def test_every_template_writes_only_own_ids() -> None:
    for template in TEMPLATES.values():
        ids = [template.credential_id, *template.workflow_ids()]
        assert all(OWN.fullmatch(own) for own in ids)
        assert len(set(ids)) == len(ids)


def test_the_jira_workflows_get_the_site_own_ids_and_the_own_credential() -> None:
    workflows = JIRA.render(SITE, PIPELINES)
    assert [w["id"] for w in workflows] == [
        "ConnJiraRead0001",
        "ConnJiraWrite001",
        "ConnJiraMeta0001",
    ]
    assert all(w["name"].endswith("(angeschlossen)") and w["active"] is False for w in workflows)
    text = json.dumps(workflows)
    assert JIRA.placeholder not in text
    assert SITE in text
    # The repo's credential and webhook IDs are gone: n8n-import and n8n-connect never collide.
    assert "JiraCredential01" not in text
    references = {
        reference["id"]
        for workflow in workflows
        for node in workflow["nodes"]
        for reference in node.get("credentials", {}).values()
    }
    assert references == {PIPELINE_TOKEN_ID, JIRA.credential_id}
    hooks = [n for w in workflows for n in w["nodes"] if "webhookId" in n]
    assert hooks
    assert all(n["webhookId"].startswith("conn-") for n in hooks)
    # The webhook paths stay, so the connector calls jira/read and jira/write as before.
    paths = {n["parameters"]["path"] for n in hooks}
    assert paths == {"jira/read", "jira/write", "jira/meta"}


@pytest.mark.parametrize(
    "site",
    [
        "http://beispiel.atlassian.net",
        "https://beispiel.atlassian.net/",
        "https://evil.example/jira",
        "https://atlassian.net",
        "https://beispiel.atlassian.net.evil.example",
        "",
    ],
)
def test_a_jira_site_must_be_an_atlassian_cloud_site(site: str) -> None:
    with pytest.raises(InvalidConnectionError, match="Adresse"):
        JIRA.check_site(site)


def test_the_site_is_trimmed() -> None:
    assert JIRA.check_site(f"  {SITE} ") == SITE


@pytest.mark.parametrize(
    "values",
    [
        {"email": "a@beispiel.test"},
        {"email": " ", "api_token": "t"},
        {"email": "a@beispiel.test", "api_token": "zeile\nzwei"},
        {"email": "a@beispiel.test", "api_token": "x" * 513},
    ],
)
def test_missing_or_odd_values_are_refused_without_naming_them(values: dict[str, str]) -> None:
    with pytest.raises(InvalidConnectionError) as error:
        JIRA.check_values(values)
    assert "zeile" not in str(error.value)


def test_the_credential_carries_the_values_and_only_the_site_host() -> None:
    values = JIRA.check_values({"email": " a@beispiel.test ", "api_token": "geheim"})
    credential = JIRA.credential(SITE, values)
    assert credential["id"] == JIRA.credential_id
    assert credential["data"] == {
        "email": "a@beispiel.test",
        "apiToken": "geheim",
        "domain": SITE,
        "allowedHttpRequestDomains": "domains",
        "allowedDomains": "beispiel.atlassian.net",
    }
    cleared = JIRA.cleared_credential()
    assert cleared["id"] == JIRA.credential_id
    assert cleared["data"]["apiToken"] == cleared["data"]["email"] == ""
    assert cleared["data"]["allowedDomains"] == "jira-site.invalid"
