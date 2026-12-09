"""Templates of the systems an admin may connect (decision 0053): own IDs, the site, no secrets."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.connectors.catalog import (
    CONNECTED_AFTER,
    INVOICE_FOLDER,
    PIPELINE_TOKEN_ID,
    TEMPLATES,
    InvalidConnectionError,
)
from app.connectors.connections import _N8nProbe
from app.connectors.errors import NotFoundError

PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"
JIRA = TEMPLATES["jira"]
ZAMMAD = TEMPLATES["zammad"]
ERPNEXT = TEMPLATES["erpnext"]
HUBSPOT = TEMPLATES["hubspot"]
LEXWARE = TEMPLATES["lexware"]
GMAIL = TEMPLATES["gmail"]
IMAP = TEMPLATES["imap"]
MOCK_ZAMMAD = "http://mocks:8100/zammad"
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


def test_the_zammad_templates_get_the_site_own_ids_and_the_own_credential() -> None:
    workflows = ZAMMAD.render(MOCK_ZAMMAD, PIPELINES)
    assert [w["id"] for w in workflows] == ["ConnZammadRead01", "ConnZammadWrit01"]
    text = json.dumps(workflows)
    assert ZAMMAD.placeholder not in text
    assert f"{MOCK_ZAMMAD}/api/v1/tickets" in text
    assert "ZammadTemplate01" not in text
    references = {
        reference["id"]
        for workflow in workflows
        for node in workflow["nodes"]
        for reference in node.get("credentials", {}).values()
    }
    assert references == {PIPELINE_TOKEN_ID, ZAMMAD.credential_id}
    paths = {n["parameters"]["path"] for w in workflows for n in w["nodes"] if "webhookId" in n}
    assert paths == {"zammad/read", "zammad/write"}


@pytest.mark.parametrize("site", ["https://support.beispiel.de", MOCK_ZAMMAD])
def test_a_zammad_site_is_a_public_host_or_exactly_the_mock(site: str) -> None:
    assert ZAMMAD.check_site(site) == site


@pytest.mark.parametrize(
    "site",
    [
        "http://support.beispiel.de",
        "https://support.beispiel.de/",
        "https://support.beispiel.de/zammad",
        "https://support.beispiel.de:8443",
        "https://10.0.0.5",
        "https://localhost",
        "http://mocks:8100/zammad/",
        "http://mocks:8100/tickets",
        "http://postgres:5432/zammad",
    ],
)
def test_other_zammad_sites_are_refused(site: str) -> None:
    with pytest.raises(InvalidConnectionError, match="Adresse"):
        ZAMMAD.check_site(site)


def test_the_zammad_credential_sends_the_token_only_to_the_site_host() -> None:
    credential = ZAMMAD.credential(MOCK_ZAMMAD, ZAMMAD.check_values({"api_token": "geheim"}))
    assert credential["type"] == "httpHeaderAuth"
    assert credential["data"] == {
        "name": "Authorization",
        "value": "Token token=geheim",
        "allowedHttpRequestDomains": "domains",
        "allowedDomains": "mocks",
    }
    assert ZAMMAD.cleared_credential()["data"]["value"] == ""


def test_every_template_names_its_kind_and_the_ticket_systems_read_a_ticket() -> None:
    assert {system: t.kind for system, t in TEMPLATES.items()} == {
        "jira": "ticket",
        "zammad": "ticket",
        "erpnext": "erp",
        "hubspot": "crm",
        "lexware": "accounting",
        "gmail": "mail",
        "imap": "mail",
    }


@pytest.mark.parametrize(
    "site", ["https://gmail.googleapis.com/", "https://www.googleapis.com", "http://mocks:8100"]
)
def test_gmail_is_only_googles_api_or_exactly_the_mock(site: str) -> None:
    assert GMAIL.check_site(" https://gmail.googleapis.com ") == "https://gmail.googleapis.com"
    assert GMAIL.check_site("http://mocks:8100/gmail") == "http://mocks:8100/gmail"
    with pytest.raises(InvalidConnectionError, match="Adresse"):
        GMAIL.check_site(site)


def test_gmail_gets_the_time_of_connecting_and_is_disconnected_without_secrets() -> None:
    """Decision 0060: the token comes only through the sign-in; mails only from then on."""
    assert (GMAIL.oauth, GMAIL.fields) == (True, ())
    workflows = GMAIL.render(
        "https://gmail.googleapis.com", PIPELINES, {CONNECTED_AFTER: "1765000000"}
    )
    assert [w["id"] for w in workflows] == ["ConnGmailRead001", "ConnGmailWrit001"]
    text = json.dumps(workflows)
    assert "gmail-site.invalid" not in text
    assert CONNECTED_AFTER not in text
    assert "1765000000 * 1000" in text
    # Disconnected: no client, no token, and the credential may only go to the placeholder.
    cleared = GMAIL.cleared_credential()
    assert (cleared["id"], cleared["type"]) == ("ConnGmailCred001", "gmailOAuth2")
    assert cleared["data"] == {
        "allowedHttpRequestDomains": "domains",
        "allowedDomains": "gmail-site.invalid",
    }


def test_the_lexware_key_goes_only_to_lexware_and_both_pipelines_are_rendered() -> None:
    """Decision 0055: one host, the key as bearer; reading and booking."""
    values = LEXWARE.check_values({"api_key": "geheim"})
    credential = LEXWARE.credential(LEXWARE.check_site("https://api.lexware.io"), values)
    assert (credential["data"]["value"], credential["data"]["allowedDomains"]) == (
        "Bearer geheim",
        "api.lexware.io",
    )
    for site in ("https://app.lexware.de", "https://api.lexware.io/v1", "http://api.lexware.io"):
        with pytest.raises(InvalidConnectionError, match="Adresse"):
            LEXWARE.check_site(site)
    workflows = LEXWARE.render("http://mocks:8100/lexware", PIPELINES)
    assert [w["id"] for w in workflows] == ["ConnLexwareRead1", "ConnLexwareWrit1"]
    assert "lexware-site.invalid" not in json.dumps(workflows)


def test_the_hubspot_service_key_goes_only_to_hubspot_as_a_bearer_token() -> None:
    """Decision 0055: one host, the key as bearer; empty when disconnecting."""
    values = HUBSPOT.check_values({"service_key": "pat-eu1-geheim"})
    credential = HUBSPOT.credential(HUBSPOT.check_site("https://api.hubapi.com"), values)
    assert credential["data"] == {
        "name": "Authorization",
        "value": "Bearer pat-eu1-geheim",
        "allowedHttpRequestDomains": "domains",
        "allowedDomains": "api.hubapi.com",
    }
    assert HUBSPOT.cleared_credential()["data"]["value"] == ""
    for site in ("https://app.hubspot.com", "https://api.hubapi.com/", "http://api.hubapi.com"):
        with pytest.raises(InvalidConnectionError, match="Adresse"):
            HUBSPOT.check_site(site)
    (workflow,) = HUBSPOT.render("http://mocks:8100/hubspot", PIPELINES)
    assert workflow["id"] == "ConnHubspotRead1"
    assert "hubspot-site.invalid" not in json.dumps(workflow)


def test_the_erpnext_credential_sends_key_and_secret_only_to_the_site_host() -> None:
    """Frappe's token authentication (decision 0055); empty when disconnecting."""
    values = ERPNEXT.check_values({"api_key": " schluessel ", "api_secret": "geheim"})
    credential = ERPNEXT.credential("https://firma.frappe.cloud", values)
    assert credential["type"] == "httpHeaderAuth"
    assert credential["data"] == {
        "name": "Authorization",
        "value": "token schluessel:geheim",
        "allowedHttpRequestDomains": "domains",
        "allowedDomains": "firma.frappe.cloud",
    }
    assert ERPNEXT.cleared_credential()["data"]["value"] == ""
    with pytest.raises(InvalidConnectionError, match="API Secret"):
        ERPNEXT.check_values({"api_key": "schluessel", "api_secret": ""})


@pytest.mark.parametrize(
    "site",
    [
        "http://firma.frappe.cloud",
        "https://firma.frappe.cloud/",
        "https://firma.frappe.cloud/app",
        "https://10.0.0.5",
        "http://mocks:8100/erp",
        "http://mocks:8100/zammad",
    ],
)
def test_other_erpnext_sites_are_refused(site: str) -> None:
    with pytest.raises(InvalidConnectionError, match="Adresse"):
        ERPNEXT.check_site(site)


def test_the_erpnext_workflow_gets_the_site_and_its_own_ids() -> None:
    (workflow,) = ERPNEXT.render("http://mocks:8100/erpnext", PIPELINES)
    assert workflow["id"] == "ConnErpnextRead1"
    text = json.dumps(workflow)
    assert "erpnext-site.invalid" not in text
    assert "ErpnextTemplate1" not in text
    assert "http://mocks:8100/erpnext/api/resource/" in text
    assert ERPNEXT.check_site("https://firma.frappe.cloud") == "https://firma.frappe.cloud"


class _Reader:
    """Records which read a connection test makes; the object never exists."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def __getattr__(self, name: str) -> Any:
        async def read(system: str, external_id: str) -> None:
            self.calls.append((name, system, external_id))
            raise NotFoundError(external_id)

        return read


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("kind", "read"),
    [
        ("ticket", "get_ticket"),
        ("crm", "get_contact"),
        ("erp", "get_document"),
        ("accounting", "get_document"),
        ("mail", "get_message"),
    ],
)
async def test_the_connection_test_reads_an_object_of_the_kind(kind: Any, read: str) -> None:
    """Decision 0055: "not found" proves that the system answered, for every kind."""
    reader = _Reader()
    await _N8nProbe(reader).read_test("hubspot", kind, "X-1")  # type: ignore[arg-type]
    assert reader.calls == [(read, "hubspot", "X-1")]


@pytest.mark.parametrize(
    "site",
    [
        "http://mail-bridge:8300/gmail",
        "http://mail-bridge:8300/gmx/",
        "http://mail-bridge:8300",
        "https://imap.gmx.net",
        "http://mocks:8100/gmx",
    ],
)
def test_imap_is_only_one_of_the_providers_at_mail_bridge(site: str) -> None:
    """Decision 0061: the provider is chosen, never a host; GreenMail only for the tests."""
    for key in ("gmx", "webde", "ionos", "strato", "greenmail"):
        assert IMAP.check_site(f"http://mail-bridge:8300/{key}") == f"http://mail-bridge:8300/{key}"
    with pytest.raises(InvalidConnectionError, match="Anbieter"):
        IMAP.check_site(site)


def test_imap_offers_the_four_providers_by_name() -> None:
    assert IMAP.site_options == (
        ("http://mail-bridge:8300/gmx", "GMX"),
        ("http://mail-bridge:8300/webde", "WEB.DE"),
        ("http://mail-bridge:8300/ionos", "IONOS"),
        ("http://mail-bridge:8300/strato", "STRATO"),
    )


def test_the_mailbox_password_goes_only_to_mail_bridge() -> None:
    values = IMAP.check_values({"user": " agent@gmx.de ", "password": " geheim "})
    assert values == {"user": "agent@gmx.de", "password": " geheim "}
    credential = IMAP.credential("http://mail-bridge:8300/gmx", values)
    assert (credential["id"], credential["type"]) == ("ConnImapCred0001", "httpBasicAuth")
    assert credential["data"] == {
        "user": "agent@gmx.de",
        "password": " geheim ",
        "allowedHttpRequestDomains": "domains",
        "allowedDomains": "mail-bridge",
    }
    cleared = IMAP.cleared_credential()["data"]
    assert (cleared["user"], cleared["password"], cleared["allowedDomains"]) == (
        "",
        "",
        "imap-site.invalid",
    )


def test_imap_gets_the_provider_the_time_of_connecting_and_the_folder_of_invoices() -> None:
    workflows = IMAP.render(
        "http://mail-bridge:8300/webde",
        PIPELINES,
        {CONNECTED_AFTER: "1765000000", INVOICE_FOLDER: "Belege \\u00e4"},
    )
    assert [w["id"] for w in workflows] == ["ConnImapRead0001", "ConnImapWrite001"]
    text = json.dumps(workflows)
    assert "imap-site.invalid" not in text
    assert CONNECTED_AFTER not in text
    assert INVOICE_FOLDER not in text
    nodes = {node["name"]: node for w in workflows for node in w["nodes"]}
    query = {
        q["name"]: q["value"]
        for q in nodes["HTTP List"]["parameters"]["queryParameters"]["parameters"]
    }
    assert query["since"] == "1765000000"
    # The folder comes as the content of a JSON string (ConnectionService._mail_extra).
    assert query["folder"] == "Belege ä"
    assert nodes["HTTP Send"]["parameters"]["url"] == "=http://mail-bridge:8300/webde/send"
    assert nodes["HTTP Send"]["credentials"] == {
        "httpBasicAuth": {"id": "ConnImapCred0001", "name": "imap (angeschlossen)"}
    }
