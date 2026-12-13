"""The address rule of the Gmail pipeline, run by node as n8n does."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Final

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


def _checks() -> set[str]:
    found: set[str] = set()
    for node in json.loads(TEMPLATE.read_text(encoding="utf-8"))["nodes"]:
        output = str(node["parameters"].get("jsonOutput", ""))
        found |= set(re.findall(r"const checked = .*?\.pop\(\); \};", output))
    return found


_GOOD: Final = (
    "mx.google.com; dkim=pass header.i=@kunde.test header.s=s1; spf=pass (google.com: domain of"
    " a@kunde.test designates 192.0.2.1 as permitted sender) smtp.mailfrom=a@kunde.test;"
    " dmarc=pass (p=NONE sp=NONE dis=NONE) header.from=kunde.test"
)


@pytest.mark.parametrize(
    ("header", "sender", "passed"),
    [
        (_GOOD, "a@kunde.test", True),
        (_GOOD, "A@Kunde.TEST", True),
        # Passed for another domain than that of the sender.
        (_GOOD, "a@andere.test", False),
        ("mx.google.com; dmarc=fail (p=REJECT) header.from=kunde.test", "a@kunde.test", False),
        # Not written by Gmail's own server.
        ("mx.example.test; dmarc=pass header.from=kunde.test", "a@kunde.test", False),
        # A pass only inside a comment or a quoted text of the sender.
        (
            'mx.google.com; spf=pass (domain of "x; dmarc=pass header.from=kunde.test"@b.test)'
            " smtp.mailfrom=b.test; dmarc=fail header.from=kunde.test",
            "a@kunde.test",
            False,
        ),
        (
            'mx.google.com; spf=pass smtp.mailfrom="x; dmarc=pass header.from=kunde.test"@b.test;'
            " dmarc=none header.from=kunde.test",
            "a@kunde.test",
            False,
        ),
        ("", "a@kunde.test", False),
        (_GOOD, "", False),
    ],
)
def test_only_gmails_own_dmarc_pass_for_the_senders_domain_counts(
    header: str, sender: str, passed: bool
) -> None:
    (rule,) = _checks()
    node = shutil.which("node")
    assert node is not None
    script = (
        f"{rule} console.log(JSON.stringify(checked({json.dumps(header)}, {json.dumps(sender)})))"
    )
    result = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True)
    assert json.loads(result.stdout) is passed
