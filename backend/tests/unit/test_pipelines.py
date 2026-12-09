"""Static rules for the n8n workflows in the repo (no n8n needed)."""

import json
from pathlib import Path
from typing import Any

import pytest

PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"
# Templates are only connected on the page Pipelines (decision 0053); the same rules apply.
TEMPLATES = sorted(PIPELINES.glob("*/templates/*.json"))
WORKFLOWS = sorted([*PIPELINES.glob("*/workflows/*.json"), *TEMPLATES])
MOCK_WORKFLOWS = [path for path in WORKFLOWS if path.parts[-3].startswith("mock-")]
WRITE_WORKFLOWS = [path for path in WORKFLOWS if path.stem.endswith("-write")]
# Split Out only splits a list into items (decision 0018, addendum of 08.12.2026).
ALLOWED_NODES = {
    f"n8n-nodes-base.{name}"
    for name in (
        "webhook",
        "respondToWebhook",
        "httpRequest",
        "jira",
        "set",
        "switch",
        "if",
        "splitOut",
        # Only Base64 to a file, for the original of a booking (decision 0055).
        "convertToFile",
    )
}
ID_CHECK = "/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test($json.body.params.id)"
ZAMMAD_ID_CHECK = "/^[1-9][0-9]{0,9}$/.test($json.body.params.id)"
ERPNEXT_ID_CHECK = "/^[A-Za-z0-9][A-Za-z0-9._-]{0,139}$/.test($json.body.params.id)"
HUBSPOT_ID_CHECK = "/^[1-9][0-9]{0,19}$/.test($json.body.params.id)"
LEXWARE_ID_CHECK = (
    "/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test($json.body.params.id)"
)
HUBSPOT_API = "=https://hubspot-site.invalid/crm/objects/2026-09/companies"
# A Gmail message ID: hex digits today, base64url to be safe (decision 0060).
GMAIL_ID_CHECK = "/^[A-Za-z0-9_-]{1,64}$/.test($json.body.params.id)"
# Per program of a template: the placeholder site with the API path, the template's credential,
# the check of an ID before it reaches a URL and the only URLs a read pipeline may POST to: a
# search whose filters are a body, as HubSpot's (decisions 0053, 0055).
TEMPLATE_RULES: dict[str, tuple[str, str, str, frozenset[str]]] = {
    "zammad": (
        "=https://zammad-site.invalid/api/v1/",
        "ZammadTemplate01",
        ZAMMAD_ID_CHECK,
        frozenset(),
    ),
    "erpnext": (
        "=https://erpnext-site.invalid/api/resource/",
        "ErpnextTemplate1",
        ERPNEXT_ID_CHECK,
        frozenset(),
    ),
    "hubspot": (
        HUBSPOT_API + "/",
        "HubspotTemplate1",
        HUBSPOT_ID_CHECK,
        frozenset({HUBSPOT_API + "/search"}),
    ),
    "lexware": (
        "=https://lexware-site.invalid/v1/",
        "LexwareTemplate1",
        LEXWARE_ID_CHECK,
        frozenset(),
    ),
    "gmail": (
        "=https://gmail-site.invalid/gmail/v1/users/me/",
        "GmailTemplate001",
        GMAIL_ID_CHECK,
        frozenset(),
    ),
    # The mail adapter mail-bridge, which speaks IMAP and SMTP (decision 0061).
    "imap": ("=https://imap-site.invalid/", "ImapTemplate0001", ID_CHECK, frozenset()),
}
# The credential type of a template's requests where it is not a header (decisions 0060, 0061).
TEMPLATE_CREDENTIAL_TYPES = {"gmail": "gmailOAuth2", "imap": "httpBasicAuth"}
# Credential types that n8n's HTTP Request takes as a generic authentication.
GENERIC_CREDENTIAL_TYPES = {"httpHeaderAuth", "httpBasicAuth"}
# The only object each write pipeline accepts.
WRITE_OBJECTS = {
    "jira-write": "ticket",
    "mock-tickets-write": "ticket",
    "mock-accounting-write": "document",
    "mock-mail-write": "message",
    "lexware-write": "document",
    "zammad-write": "ticket",
    "gmail-write": "message",
    "imap-write": "message",
}


def _load(path: Path) -> dict[str, Any]:
    workflow: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return workflow


def _nodes(workflow: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [node for node in workflow["nodes"] if node["type"] == f"n8n-nodes-base.{kind}"]


def test_all_mock_pipelines_exist() -> None:
    assert [path.stem for path in MOCK_WORKFLOWS] == [
        "mock-accounting-read",
        "mock-accounting-write",
        "mock-crm-read",
        "mock-erp-read",
        "mock-mail-read",
        "mock-mail-write",
        "mock-tickets-read",
        "mock-tickets-write",
    ]


def test_write_pipelines_are_known() -> None:
    assert [path.stem for path in WRITE_WORKFLOWS] == [
        # Mails from the agent's mailbox (decision 0060).
        "gmail-write",
        # The same over IMAP and SMTP (decision 0061).
        "imap-write",
        "jira-write",
        # Bookings in Lexware Office (decision 0055).
        "lexware-write",
        "mock-accounting-write",
        "mock-mail-write",
        "mock-tickets-write",
        "zammad-write",
    ]


def test_workflow_ids_are_unique() -> None:
    ids = [_load(path)["id"] for path in WORKFLOWS]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_nodes_auth_and_connections(path: Path) -> None:
    workflow = _load(path)
    assert {node["type"] for node in workflow["nodes"]} <= ALLOWED_NODES
    (webhook,) = _nodes(workflow, "webhook")
    assert webhook["parameters"]["authentication"] == "headerAuth"
    assert webhook["credentials"]["httpHeaderAuth"]["id"] == "PipelineToken001"
    names = {node["name"] for node in workflow["nodes"]}
    targets = {
        target["node"]
        for outputs in workflow["connections"].values()
        for output in outputs["main"]
        for target in output
    }
    assert set(workflow["connections"]) <= names
    assert targets == names - {webhook["name"]}


@pytest.mark.parametrize("path", MOCK_WORKFLOWS, ids=lambda path: path.stem)
def test_mock_pipeline_requests(path: Path) -> None:
    workflow = _load(path)
    program = path.parts[-3]
    (webhook,) = _nodes(workflow, "webhook")
    direction = path.stem.removeprefix(f"{program}-")
    assert webhook["parameters"]["path"] == f"{program}/{direction}"
    for node in _nodes(workflow, "httpRequest"):
        parameters = node["parameters"]
        assert parameters["url"].removeprefix("=").startswith("http://mocks:8100/")
        assert direction == "write" or parameters["method"] == "GET"
        assert parameters["options"]["redirect"]["redirect"]["followRedirects"] is False
        assert not node.get("retryOnFail", False)
        assert node["credentials"]["httpHeaderAuth"]["id"] == "MockToken0000001"


@pytest.mark.parametrize("path", MOCK_WORKFLOWS, ids=lambda path: path.stem)
def test_ids_are_checked_before_they_reach_a_url(path: Path) -> None:
    workflow = _load(path)
    (route,) = [node for node in workflow["nodes"] if node["name"] == "Route"]
    outputs = workflow["connections"]["Route"]["main"]
    http = {node["name"]: node for node in _nodes(workflow, "httpRequest")}
    for rule, output in zip(route["parameters"]["rules"]["values"], outputs, strict=False):
        (target,) = output
        if "params.id" in http[target["node"]]["parameters"]["url"]:
            (condition,) = rule["conditions"]["conditions"]
            assert ID_CHECK in condition["leftValue"]


@pytest.mark.parametrize("path", WRITE_WORKFLOWS, ids=lambda path: path.stem)
def test_empty_write_request_reaches_no_system(path: Path) -> None:
    """The readiness check sends an empty request to the write webhook (pipelines/README.md)."""
    workflow = _load(path)
    connections = workflow["connections"]
    (webhook,) = _nodes(workflow, "webhook")
    (first,) = connections[webhook["name"]]["main"]
    assert [target["node"] for target in first] == ["Route"]

    nodes = {node["name"]: node["parameters"] for node in workflow["nodes"]}
    rules = nodes["Route"]["rules"]["values"]
    prefix = f"={{{{ $json.body.object === '{WRITE_OBJECTS[path.stem]}' && "
    for rule in rules:
        (condition,) = rule["conditions"]["conditions"]
        assert condition["leftValue"].startswith(prefix)
    assert nodes["Route"]["options"]["fallbackOutput"] == "extra"
    outputs = connections["Route"]["main"]
    assert len(outputs) == len(rules) + 1
    assert [target["node"] for target in outputs[-1]] == ["Respond Invalid"]

    assert "Respond Invalid" not in connections
    assert nodes["Respond Invalid"]["options"]["responseCode"] == 400
    assert "invalid_request" in nodes["Respond Invalid"]["responseBody"]


@pytest.mark.parametrize("program", sorted({path.parts[-3] for path in MOCK_WORKFLOWS}))
def test_each_program_is_documented(program: str) -> None:
    folder = PIPELINES / program
    assert (folder / "README.md").is_file()
    assert (folder / "mapping.md").is_file()
    assert list((folder / "testdata").glob("*.json"))


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda path: path.stem)
def test_template_requests(path: Path) -> None:
    """Only the placeholder site, no redirects, the template credential, checked IDs."""
    workflow = _load(path)
    program = path.parts[-3]
    site, credential, id_check, read_posts = TEMPLATE_RULES[program]
    credential_type = TEMPLATE_CREDENTIAL_TYPES.get(program, "httpHeaderAuth")
    (webhook,) = _nodes(workflow, "webhook")
    direction = path.stem.removeprefix(f"{program}-")
    assert webhook["parameters"]["path"] == f"{program}/{direction}"
    for node in _nodes(workflow, "httpRequest"):
        parameters = node["parameters"]
        assert parameters["url"].startswith(site)
        # One expression at most, at the end: host and path stay fixed text (as for Jira).
        assert parameters["url"].count("{{") <= 1
        assert (
            direction == "write"
            or parameters["method"] == "GET"
            or (parameters["method"] == "POST" and parameters["url"] in read_posts)
        )
        assert parameters["options"]["redirect"]["redirect"]["followRedirects"] is False
        assert not node.get("retryOnFail", False)
        assert list(node["credentials"]) == [credential_type]
        assert node["credentials"][credential_type]["id"] == credential
        if credential_type in GENERIC_CREDENTIAL_TYPES:
            assert parameters["authentication"] == "genericCredentialType"
            assert parameters["genericAuthType"] == credential_type
        else:
            assert parameters["authentication"] == "predefinedCredentialType"
            assert parameters["nodeCredentialType"] == credential_type
    (route,) = [node for node in workflow["nodes"] if node["name"] == "Route"]
    outputs = workflow["connections"]["Route"]["main"]
    http = {node["name"]: node for node in _nodes(workflow, "httpRequest")}
    for rule, output in zip(route["parameters"]["rules"]["values"], outputs, strict=False):
        (target,) = output
        if "params.id" in http[target["node"]]["parameters"]["url"] or "params.id" in str(
            http[target["node"]]["parameters"].get("jsonBody", "")
        ):
            (condition,) = rule["conditions"]["conditions"]
            assert id_check in condition["leftValue"]


@pytest.mark.parametrize("program", sorted(TEMPLATE_RULES))
def test_the_templates_are_documented(program: str) -> None:
    folder = PIPELINES / program
    assert (folder / "README.md").is_file()
    assert (folder / "mapping.md").is_file()
    assert list((folder / "testdata").glob("*.json"))
