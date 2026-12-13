"""Slack: plain text, hidden characters, places, dialogs and the hidden input of the tokens."""

import importlib.util
import os
import stat
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.approvals.interface import ApprovalInfo, ApprovalStatus
from app.channels.interface import MessageSource, Outgoing
from app.channels.slack import (
    APPROVE,
    SlackPlace,
    change_inputs,
    escape,
    message_blocks,
    reveal_hidden,
    slack_tokens,
    submitted_args,
    text_blocks,
)
from app.core.settings import Settings

SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "slack" / "slack_key.py"
BOT, APP = "xoxb-bot-token-test", "xapp-app-token-test"


def _approval(
    action: str, args: dict[str, Any], status: ApprovalStatus = "pending"
) -> ApprovalInfo:
    now = datetime.now(UTC)
    return ApprovalInfo(
        id=uuid.uuid4(),
        case_id=uuid.uuid4(),
        area="support",
        action=action,
        action_version=1,
        system="mock-tickets",
        proposed_args=args,
        approved_args=None,
        fingerprint="f" * 64,
        reason="x",
        status=status,
        requested_by=uuid.uuid4(),
        created_at=now,
        expires_at=now,
        decided_by=None,
        decided_at=None,
        execute_until=None,
        execution=None,
    )


def _outgoing(kind: str, text: str, approval_id: uuid.UUID | None = None) -> Outgoing:
    return Outgoing(
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        external_ref="slack:T1:D1:1.1",
        kind=kind,
        text=text,
        sources=(MessageSource(label="Q1", title="Kulanz", heading="Gutschrift", source="files"),),
        approval_id=approval_id,
    )


# ----- text ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Zeile\nzwei\tTab und Leer", "Zeile\nzwei\tTab und Leer"),
        ("Rechnung" + chr(0x202E) + "gnunhceR", "Rechnung[U+202E]gnunhceR"),
        ("a" + chr(0x200B) + "b" + chr(0xA0) + "c", "a[U+200B]b[U+00A0]c"),
        ("x" + chr(0xFE0F) + "y" + chr(7), "x[U+FE0F]y[U+0007]"),
    ],
)
def test_hidden_characters_are_shown(text: str, shown: str) -> None:
    assert reveal_hidden(text) == shown


def test_markup_is_escaped() -> None:
    assert escape("<!channel> <@U1> & <https://x|y>") == (
        "&lt;!channel&gt; &lt;@U1&gt; &amp; &lt;https://x|y&gt;"
    )


def test_long_texts_are_split_into_plain_text_sections() -> None:
    blocks = text_blocks("a" * 7_000)
    assert [len(block["text"]["text"]) for block in blocks] == [3_000, 3_000, 1_000]
    assert {block["text"]["type"] for block in blocks} == {"plain_text"}


def test_places_are_parsed() -> None:
    place = SlackPlace(team="T1", channel="D1", thread="1.1")
    assert SlackPlace.parse(place.ref) == place
    assert SlackPlace.parse("web") is None
    assert SlackPlace.parse("slack:T1:D1") is None


# ----- blocks -------------------------------------------------------------------------


def test_a_proposal_has_buttons_only_while_pending() -> None:
    approval = _approval("comment_ticket", {"ticket_id": "T-1", "text": "x"})
    pending = message_blocks(_outgoing("proposal", "Vorschlag", approval.id), approval, "https://a")
    actions = [block for block in pending if block["type"] == "actions"]
    assert actions[0]["elements"][0]["action_id"] == APPROVE
    decided = _approval("comment_ticket", {"ticket_id": "T-1", "text": "x"}, "approved")
    closed = message_blocks(_outgoing("proposal", "Vorschlag", decided.id), decided, "https://a")
    assert [block for block in closed if block["type"] == "actions"] == []
    no_rights = message_blocks(_outgoing("proposal", "Vorschlag", approval.id), None, "https://a")
    assert "Web-UI" in str(no_rights)


def test_every_value_of_a_proposal_is_shown_before_the_buttons() -> None:
    """Decision 0026: whoever decides sees what will be executed, here as on the web page."""
    args = {
        "subject": "Toner",
        "description": "a" * 400 + " Ende",
        "category": "technical",
        "urgency": "normal",
        "contact_id": None,
    }
    approval = _approval("create_ticket", args)
    blocks = message_blocks(_outgoing("proposal", "Vorschlag", approval.id), approval, "https://a")
    buttons = next(n for n, block in enumerate(blocks) if block["type"] == "actions")
    values = [b for b in blocks[:buttons] if b.get("expand") is True]
    shown = [b["text"]["text"] for b in values]
    assert shown == [
        "Betreff: Toner",
        f"Beschreibung: {'a' * 400} Ende",
        "Kategorie: technical",
        "Dringlichkeit: normal",
        "Kontakt: (leer)",
    ]
    assert {b["text"]["type"] for b in values} == {"plain_text"}


def test_a_proposal_too_long_for_slack_is_decided_in_the_web_ui() -> None:
    approval = _approval("comment_ticket", {"ticket_id": "T-1", "text": "x" * 3_001})
    blocks = message_blocks(_outgoing("proposal", "Vorschlag", approval.id), approval, "https://a")
    assert [block for block in blocks if block["type"] == "actions"] == []
    assert f"https://a/freigaben/{approval.id}" in str(blocks)


def test_an_answer_shows_its_sources_as_plain_text() -> None:
    blocks = message_blocks(_outgoing("answer", "Antwort [Q1]"), None, "https://a")
    assert blocks[-1] == {
        "type": "context",
        "elements": [{"type": "plain_text", "text": "[Q1] Kulanz, Gutschrift", "emoji": False}],
    }


def test_an_answer_links_its_sources_to_the_knowledge_page() -> None:
    sources = (
        MessageSource(
            label="Q1",
            title="Kulanz *fett* <!channel>",
            heading="Gutschrift",
            source="files",
            external_id="support/kulanz regeln.pdf",
        ),
        MessageSource(label="Q2", title="x" * 100, heading="", source="articles", external_id="a1"),
        # An older message without the ID gets no button.
        MessageSource(label="Q3", title="Alt", heading="", source="files"),
    )
    outgoing = replace(_outgoing("answer", "Antwort [Q1] [Q2] [Q3]"), sources=sources)
    blocks = message_blocks(outgoing, None, "https://a")
    (links,) = [block for block in blocks if block["type"] == "actions"]
    assert [button["url"] for button in links["elements"]] == [
        "https://a/wissen/files/support/kulanz%20regeln.pdf",
        "https://a/wissen/articles/a1",
    ]
    # The title is plain text: no markup in it can act.
    assert links["elements"][0]["text"] == {
        "type": "plain_text",
        "text": "[Q1] Kulanz *fett* <!channel>",
        "emoji": False,
    }
    assert len(links["elements"][1]["text"]["text"]) == 75
    assert [b["action_id"] for b in links["elements"]] == ["open_source_0", "open_source_1"]


# ----- dialogs ------------------------------------------------------------------------


def test_the_dialog_offers_the_proposed_values() -> None:
    approval = _approval(
        "assign_ticket",
        {"ticket_id": "T-1", "assignee_name": "support-1", "assignee_id": "support-1"},
    )
    inputs = change_inputs(approval, ["support-1", "support-2"])
    assert inputs is not None
    assert [block["block_id"] for block in inputs] == ["ticket_id", "assignee_name"]
    assert inputs[1]["element"]["initial_option"]["value"] == "support-1"


def test_too_long_values_go_to_the_web_ui() -> None:
    approval = _approval("comment_ticket", {"ticket_id": "T-1", "text": "x" * 3_001})
    assert change_inputs(approval, []) is None


def test_submitted_values_get_the_format_of_the_action() -> None:
    values = {
        "ticket_id": {"value": {"type": "plain_text_input", "value": "T-1"}},
        "assignee_name": {
            "value": {"type": "static_select", "selected_option": {"value": "support-2"}}
        },
    }
    assert submitted_args("assign_ticket", values, {"support-2": "id-2"}) == {
        "ticket_id": "T-1",
        "assignee_name": "support-2",
        "assignee_id": "id-2",
    }
    # Unknown people get no id; the approvals module refuses them.
    assert submitted_args("assign_ticket", values, {})["assignee_id"] == ""


def test_tokens_are_read_from_their_own_folder(tmp_path: Path) -> None:
    settings = Settings(slack_secrets_dir=tmp_path)
    assert slack_tokens(settings) is None
    (tmp_path / "slack_bot_token").write_text(BOT, encoding="utf-8")
    assert slack_tokens(settings) is None
    (tmp_path / "slack_app_token").write_text(APP + "\n", encoding="utf-8")
    assert slack_tokens(settings) == (BOT, APP)


# ----- hidden input of the tokens -------------------------------------------------------


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("slack_key_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _enter(monkeypatch: pytest.MonkeyPatch, *values: str, terminal: bool = True) -> None:
    answers = iter(values)
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(answers))


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_tokens_are_stored_for_the_api_user_only_and_never_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    module = _load()
    _enter(monkeypatch, f" {BOT} ", APP)
    assert module.main(["set"], tmp_path) == 0
    for name, value in (("slack_bot_token", BOT), ("slack_app_token", APP)):
        target = tmp_path / name
        assert target.read_text(encoding="utf-8") == value + "\n"
        info = target.stat()
        assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (10001, 10001, 0o400)
    output = capfd.readouterr()
    assert BOT not in output.out + output.err
    assert APP not in output.out + output.err
    assert module.main(["delete"], tmp_path) == 0
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "values",
    [("", APP), (APP, BOT), (BOT, "xapp-"), (BOT, "xapp-zwei worte"), ("xoxb-ü", APP)],
    ids=str,
)
def test_invalid_tokens_store_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, values: tuple[str, str]
) -> None:
    _enter(monkeypatch, *values)
    assert _load().main(["set"], tmp_path) == 2
    assert list(tmp_path.iterdir()) == []


def test_tokens_need_a_terminal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _enter(monkeypatch, BOT, APP, terminal=False)
    assert _load().main(["set"], tmp_path) == 2
    assert list(tmp_path.iterdir()) == []
