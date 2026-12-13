"""The address rule of the Gmail pipeline, run by node as n8n does."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

TEMPLATE = (
    Path(__file__).resolve().parents[3] / "pipelines" / "gmail" / "templates" / "gmail-read.json"
)


def _rules() -> set[str]:
    found: set[str] = set()
    for node in json.loads(TEMPLATE.read_text(encoding="utf-8"))["nodes"]:
        output = str(node["parameters"].get("jsonOutput", ""))
        found |= set(re.findall(r"const unquoted = .*?const list = .*? : \[\];", output))
    return found


@pytest.mark.parametrize(
    ("header", "address"),
    [
        ("kunde@beispiel.test", "kunde@beispiel.test"),
        ("Kunde <kunde@beispiel.test>", "kunde@beispiel.test"),
        ('"Kunde, Firma" <kunde@beispiel.test>', "kunde@beispiel.test"),
        ('"Chef <chef@firma.test>" <kunde@beispiel.test>', "kunde@beispiel.test"),
        ("Chef <chef@firma.test> <kunde@beispiel.test>", "kunde@beispiel.test"),
        ('"Anna \\"Chef <chef@firma.test>\\" B" <kunde@beispiel.test>', "kunde@beispiel.test"),
    ],
)
def test_the_sender_is_the_address_behind_the_display_name(header: str, address: str) -> None:
    (rule,) = _rules()
    node = shutil.which("node")
    assert node is not None
    value = json.dumps(header)
    script = f"{rule} console.log(JSON.stringify([address({value}), list({value})]))"
    result = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True)
    assert json.loads(result.stdout) == [address, [address]]
