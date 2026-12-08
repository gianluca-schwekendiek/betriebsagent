"""Jira workflows: only the test project, one site, and the token is never overwritten."""

import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any, get_args

import pytest

from app.connectors.n8n_client import Direction

ROOT = Path(__file__).resolve().parents[3]
PIPELINES = ROOT / "pipelines"
OPS = ROOT / "ops" / "n8n"
WORKFLOWS = sorted((PIPELINES / "jira" / "workflows").glob("*.json"))
IDS = ["JiraMeta00000001", "JiraRead00000001", "JiraWrite0000001"]
META, READ, WRITE = (
    PIPELINES / "jira" / "workflows" / f"jira-{name}.json" for name in ("meta", "read", "write")
)
PLACEHOLDER = "https://jira-site.invalid"
SITE = "https://example-site.atlassian.net"
KEY_CHECK = "/^SCRUM-[1-9][0-9]{0,9}$/.test("


def _load(path: Path) -> dict[str, Any]:
    workflow: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return workflow


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _rules(workflow: dict[str, Any], name: str) -> list[str]:
    (node,) = [node for node in workflow["nodes"] if node["name"] == name]
    values = node["parameters"]["rules"]["values"]
    return [rule["conditions"]["conditions"][0]["leftValue"] for rule in values]


def _node(script: str, *args: Path, site: str | None = None) -> subprocess.CompletedProcess[str]:
    node = shutil.which("node")
    assert node is not None
    env = {key: value for key, value in os.environ.items() if key != "JIRA_SITE_URL"}
    if site is not None:
        env["JIRA_SITE_URL"] = site
    return subprocess.run(
        [node, str(OPS / script), *map(str, args)],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def test_workflow_ids() -> None:
    assert [_load(path)["id"] for path in WORKFLOWS] == IDS


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_requests_use_only_the_configured_site(path: Path) -> None:
    requests = [n for n in _load(path)["nodes"] if n["type"] == "n8n-nodes-base.httpRequest"]
    assert requests
    for node in requests:
        parameters = node["parameters"]
        assert parameters["url"].removeprefix("=").startswith(f"{PLACEHOLDER}/rest/api/")
        assert parameters["nodeCredentialType"] == "jiraSoftwareCloudApi"
        assert node["credentials"]["jiraSoftwareCloudApi"]["id"] == "JiraCredential01"
        assert parameters["options"]["redirect"]["redirect"]["followRedirects"] is False
        assert parameters["options"]["timeout"] == 5000
        assert not node.get("retryOnFail", False)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_expressions_are_not_cut_off(path: Path) -> None:
    # n8n ends an expression at the first "}}".
    for text in _strings(_load(path)):
        if text.startswith("={{"):
            assert text.endswith("}}")
            assert text.count("}}") == 1


def test_only_the_test_project_is_reachable() -> None:
    read, write = _load(READ), _load(WRITE)
    create, *existing = _rules(write, "Route")
    assert "'create'" in create
    for rule in [
        *_rules(read, "Route"),
        *_rules(read, "Result"),
        *existing,
        *_rules(write, "Checked"),
        *_rules(write, "Read Back"),
    ]:
        assert KEY_CHECK in rule
    (create_issue,) = [n for n in write["nodes"] if n["name"] == "HTTP Create Issue"]
    assert "project: { key: 'SCRUM' }" in create_issue["parameters"]["jsonBody"]


def test_existing_issues_are_checked_before_every_write() -> None:
    write = _load(WRITE)
    connections = write["connections"]
    route = [output[0]["node"] for output in connections["Route"]["main"]]
    assert route == ["HTTP Create Issue", *["HTTP Check Issue"] * 3, "Respond Invalid"]
    assert connections["HTTP Check Issue"]["main"][0][0]["node"] == "Checked"
    writers = [
        node["name"]
        for node in write["nodes"]
        if node["type"] == "n8n-nodes-base.httpRequest" and node["parameters"]["method"] != "GET"
    ]
    assert writers == ["HTTP Create Issue", "HTTP Add Comment", "HTTP Assign", "HTTP Transition"]
    for node in write["nodes"]:
        if node["name"] in writers[1:]:
            assert "$('HTTP Check Issue').first().json.body.key" in node["parameters"]["url"]
    # After a write, a failed read never looks like a rejected write.
    for name in ("Read Back", "Comments Result"):
        assert connections[name]["main"][1][0]["node"] == "Respond Outcome Unknown"


def test_jira_is_skipped_without_a_site_and_filled_in_with_one(tmp_path: Path) -> None:
    current, target = tmp_path / "current", tmp_path / "changed"
    current.mkdir()
    target.mkdir()
    for site in (None, ""):
        skipped = _node("changed-workflows.js", PIPELINES, current, target, site=site)
        assert skipped.returncode == 0
        assert not set(IDS) & set(skipped.stdout.split())

    selected = _node("changed-workflows.js", PIPELINES, current, target, site=SITE)
    assert selected.returncode == 0
    assert set(IDS) <= set(selected.stdout.split())
    for workflow_id in IDS:
        text = (target / f"{workflow_id}.json").read_text(encoding="utf-8")
        assert PLACEHOLDER not in text
        assert f"{SITE}/rest/api/" in text


@pytest.mark.parametrize(
    "site",
    [
        "http://secret-site.atlassian.net",
        "https://secret-site.atlassian.net/",
        "https://secret-site.example.com",
        "https://secret-site.atlassian.net.example.com",
        "https://user@secret-site.atlassian.net",
    ],
)
def test_invalid_site_is_rejected_without_printing_it(tmp_path: Path, site: str) -> None:
    result = _node("changed-workflows.js", PIPELINES, tmp_path, tmp_path, site=site)
    assert result.returncode != 0
    assert "secret-site" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("ids", "created", "ok"),
    [
        (["PipelineToken001"], True, True),
        (["PipelineToken001", "JiraCredential01"], False, True),
        (["JiraCredential01"], False, False),
        ([], False, False),
    ],
)
def test_placeholder_is_created_only_if_it_is_missing(
    tmp_path: Path, ids: list[str], created: bool, ok: bool
) -> None:
    export, target = tmp_path / "export.json", tmp_path / "jira.json"
    export.write_text(json.dumps([{"id": i, "data": "encrypted"} for i in ids]), encoding="utf-8")
    result = _node("jira-placeholder.js", export, target, site=SITE)
    assert (result.returncode == 0, target.exists()) == (ok, created)
    if created:
        (credential,) = json.loads(target.read_text(encoding="utf-8"))
        assert credential["id"] == "JiraCredential01"
        assert credential["data"] == {
            "email": "",
            "apiToken": "",
            "domain": SITE,
            "allowedHttpRequestDomains": "domains",
            "allowedDomains": "example-site.atlassian.net",
        }


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_only_scrum_keys_are_allowed(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count("/^SCRUM-[1-9]") == text.count("-[1-9][0-9]{0,9}$/")
    assert "TEST" not in text


def test_metadata_pipeline_only_reads_settings_of_the_space() -> None:
    meta = _load(META)
    requests = [n for n in meta["nodes"] if n["type"] == "n8n-nodes-base.httpRequest"]
    assert {node["parameters"]["method"] for node in requests} == {"GET"}
    assert [node["parameters"]["url"].removeprefix("=") for node in requests] == [
        f"{PLACEHOLDER}/rest/api/3/issue/{{{{ $json.body.params.id }}}}?fields=issuetype",
        f"{PLACEHOLDER}/rest/api/3/issue/createmeta/SCRUM/issuetypes?maxResults=50",
        f"{PLACEHOLDER}/rest/api/3/issue/createmeta/SCRUM/issuetypes/"
        "{{ $json.body.params.id }}?maxResults=50",
        f"{PLACEHOLDER}/rest/api/3/project/SCRUM/statuses",
    ]
    issue_type, _, fields, _ = _rules(meta, "Route")
    assert KEY_CHECK in issue_type
    assert "/^[1-9][0-9]{0,9}$/.test($json.body.params.id)" in fields
    assert KEY_CHECK in _rules(meta, "Result")[0]


def test_connector_cannot_call_the_metadata_pipeline() -> None:
    assert get_args(Direction) == ("read", "write")


def _parameter(workflow: dict[str, Any], node_name: str, name: str) -> str:
    (node,) = [node for node in workflow["nodes"] if node["name"] == node_name]
    return str(node["parameters"][name])


def test_writes_use_ids_for_type_priority_and_status() -> None:
    write = _load(WRITE)
    create = _parameter(write, "HTTP Create Issue", "jsonBody")
    assert "issuetype: { id: '10003' }" in create
    assert "priority: { id: ({ low: '4', normal: '3', high: '2' })[" in create
    target = "t.to.id === ({ open: '10000', in_progress: '10001', closed: '10003' })["
    (found,) = _rules(write, "Transition Found")
    assert target in found
    assert found.endswith(".length === 1 }}")
    assert target in _parameter(write, "HTTP Transition", "jsonBody")


@pytest.mark.parametrize("path", [READ, WRITE], ids=lambda path: path.stem)
def test_priorities_are_read_by_id_and_statuses_by_category(path: Path) -> None:
    mapping = _parameter(_load(path), "Map Ticket", "jsonOutput")
    ids = "({ '1': 'high', '2': 'high', '3': 'normal', '4': 'low', '5': 'low' })"
    assert f"{ids}[i.fields.priority.id]" in mapping
    categories = "({ 'new': 'open', indeterminate: 'in_progress', done: 'closed' })"
    assert f"{categories}[i.fields.status.statusCategory.key]" in mapping


def _conjuncts(expression: str) -> list[str]:
    """Split `={{ a && b }}` at the top level; a top-level `||` would bypass the checks."""
    text = expression.removeprefix("={{").removesuffix("}}").strip()
    parts, depth, start = [], 0, 0
    for index, char in enumerate(text):
        depth += (char in "([{") - (char in ")]}")
        if depth == 0:
            assert text[index : index + 2] != "||", expression
            if text[index : index + 2] == "&&":
                parts.append(text[start:index].strip())
                start = index + 2
    return [*parts, text[start:].strip()]


def test_key_checks_cannot_be_bypassed() -> None:
    read, write, meta = _load(READ), _load(WRITE), _load(META)
    read_get, read_list = _rules(read, "Route")
    requested = [read_get, *_rules(write, "Route")[1:], _rules(meta, "Route")[0]]
    returned = [
        *_rules(read, "Result"),
        *_rules(write, "Checked"),
        *_rules(write, "Read Back"),
        _rules(meta, "Result")[0],
    ]
    for rule in requested:
        assert f"{KEY_CHECK}$json.body.params.id)" in _conjuncts(rule)
    for rule in returned:
        assert f"{KEY_CHECK}$json.body.key)" in _conjuncts(rule)
        assert "$json.statusCode === 200" in _conjuncts(rule)
    # The list (08.12.2026): the key it continues after is checked just as strictly, and so is
    # every key that comes back.
    after = "$json.body.params.after"
    assert (
        f"({after} === undefined || (typeof {after} === 'string' && {KEY_CHECK}{after})))"
        in _conjuncts(read_list)
    )
    _, listed = _rules(read, "List Result")
    assert f"$json.body.issues.every(i => {KEY_CHECK}i.key))" in _conjuncts(listed)
    assert "$json.statusCode === 200" in _conjuncts(listed)
    with pytest.raises(AssertionError):
        _conjuncts("={{ true || " + KEY_CHECK + "$json.body.key) }}")


def test_write_branches_match_their_rules() -> None:
    write = _load(WRITE)
    for rule, part in zip(
        _rules(write, "Checked"),
        ["op === 'comment'", "params.assignee !== undefined", "params.status !== undefined"],
        strict=True,
    ):
        assert part in rule
    targets = {
        name: [output[0]["node"] for output in write["connections"][name]["main"]]
        for name in ("Checked", "Transition Found", "Written")
    }
    assert targets == {
        "Checked": [
            "HTTP Add Comment",
            "HTTP Assign",
            "HTTP Get Transitions",
            "Respond Check Error",
        ],
        "Transition Found": ["HTTP Transition", "Respond Transition Error"],
        "Written": ["HTTP Get Issue", "Respond Write Error"],
    }
    for name in ("HTTP Create Issue", "HTTP Add Comment", "HTTP Assign", "HTTP Transition"):
        assert write["connections"][name]["main"][0][0]["node"] == "Written"
    assert _rules(write, "Written") == [
        "={{ $json.statusCode === 201 || $json.statusCode === 204 }}"
    ]


def test_error_codes() -> None:
    def code(path: Path, node_name: str) -> Any:
        (node,) = [node for node in _load(path)["nodes"] if node["name"] == node_name]
        return node["parameters"]["options"]["responseCode"]

    lookup = (
        "={{ [200, 404].includes($json.statusCode) ? 404 : $json.statusCode === 400 ? 400 : 502 }}"
    )
    assert code(READ, "Respond Error") == code(WRITE, "Respond Check Error") == lookup
    assert code(WRITE, "Respond Transition Error") == "={{ $json.statusCode === 200 ? 400 : 502 }}"
    assert code(WRITE, "Respond Write Error") == (
        "={{ $json.statusCode === 404 ? 404 "
        ": [400, 409, 413, 422].includes($json.statusCode) ? 400 : 502 }}"
    )
    assert code(READ, "Respond Upstream Error") == 502
    assert code(WRITE, "Respond Outcome Unknown") == 502


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_failed_requests_reach_the_error_branch(path: Path) -> None:
    for node in _load(path)["nodes"]:
        if node["type"] == "n8n-nodes-base.httpRequest":
            assert node["onError"] == "continueRegularOutput"
            response = node["parameters"]["options"]["response"]["response"]
            assert response == {
                "fullResponse": True,
                "neverError": True,
                "responseFormat": "json",
            }
            url = node["parameters"]["url"]
            assert url.count("{{") == url.count("}}") <= 1


def test_only_published_jira_workflows_are_unpublished_without_a_site(tmp_path: Path) -> None:
    exported = [
        {"id": IDS[0], "active": True, "activeVersionId": "v1"},
        {"id": IDS[1], "active": False, "activeVersionId": "v1"},
        {"id": IDS[2], "active": False, "activeVersionId": None},
        {"id": "MockCrmRead00001", "active": True, "activeVersionId": "v1"},
        {"id": "EditorWorkflow01", "active": True, "activeVersionId": "v1"},
    ]
    for workflow in exported:
        (tmp_path / f"{workflow['id']}.json").write_text(json.dumps(workflow), encoding="utf-8")
    for site in (None, ""):
        result = _node("jira-published.js", PIPELINES, tmp_path, site=site)
        assert (result.returncode, result.stdout.split()) == (0, IDS[:2])
    result = _node("jira-published.js", PIPELINES, tmp_path, site=SITE)
    assert (result.returncode, result.stdout) == (0, "")
