"""ops/n8n/changed-workflows.js selects only workflows that differ from n8n."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "n8n" / "changed-workflows.js"
WORKFLOW: dict[str, Any] = {
    "id": "Test000000000001",
    "name": "test",
    "nodes": [{"id": "1", "name": "A"}, {"id": "2", "name": "B"}],
    "connections": {},
    "settings": {"executionOrder": "v1"},
    "active": False,
}
EXPORTED = WORKFLOW | {"active": True, "versionId": "v1", "activeVersionId": "v1"}


def _changed(tmp_path: Path, exported: dict[str, Any] | None) -> list[str]:
    node = shutil.which("node")
    assert node is not None
    source = tmp_path / "pipelines" / "test" / "workflows"
    current, target = tmp_path / "current", tmp_path / "changed"
    for folder in (source, current, target):
        folder.mkdir(parents=True)
    (tmp_path / "pipelines" / "README.md").write_text("x", encoding="utf-8")
    (source / "test.json").write_text(json.dumps(WORKFLOW), encoding="utf-8")
    if exported is not None:
        (current / "export.json").write_text(json.dumps(exported), encoding="utf-8")
    result = subprocess.run(
        [node, str(SCRIPT), str(tmp_path / "pipelines"), str(current), str(target)],
        check=True,
        capture_output=True,
        text=True,
    )
    ids = result.stdout.split()
    assert sorted(path.stem for path in target.iterdir()) == ids
    return ids


def test_published_and_identical_workflow_is_skipped(tmp_path: Path) -> None:
    reordered = dict(reversed(EXPORTED.items())) | {"updatedAt": "2026-11-29T00:00:00Z"}
    assert _changed(tmp_path, reordered) == []


@pytest.mark.parametrize(
    "exported",
    [
        None,
        EXPORTED | {"id": "Other00000000001"},
        EXPORTED | {"active": False},
        EXPORTED | {"isArchived": True},
        EXPORTED | {"activeVersionId": None},
        EXPORTED | {"activeVersionId": "v0"},
        EXPORTED | {"name": "edited"},
        EXPORTED | {"nodes": list(reversed(WORKFLOW["nodes"]))},
        EXPORTED | {"connections": {"A": {}}},
        EXPORTED | {"settings": {}},
    ],
)
def test_missing_unpublished_or_different_workflow_is_selected(
    tmp_path: Path, exported: dict[str, Any] | None
) -> None:
    assert _changed(tmp_path, exported) == [WORKFLOW["id"]]
