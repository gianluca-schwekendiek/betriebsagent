"""Canonical models: strict validation, and the pipeline test data matches them."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.connectors.canonical import (
    MAX_FILE_BYTES,
    Appointment,
    Article,
    CanonicalBase,
    Contact,
    Document,
    DocumentDraft,
    FileUpload,
    Message,
    MessageDraft,
    Task,
    Ticket,
    TicketDraft,
    TicketUpdate,
)

PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"
MODELS: dict[str, type[CanonicalBase]] = {
    model.object_name: model
    for model in (Contact, Article, Document, Ticket, Task, Appointment, Message)
}
BASE = {"source_system": "mock-erp", "external_id": "X-1", "synced_at": "2026-11-28T10:00:00Z"}
ARTICLE: dict[str, Any] = BASE | {
    "number": "X-1",
    "name": "Test",
    "unit": "STK",
    "price": "4.90",
    "currency": "EUR",
    "stock": "0",
}


def _success_cases() -> list[Any]:
    cases = []
    for path in sorted(PIPELINES.glob("*/testdata/*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["status"] == 200:
            cases.append(pytest.param(data, id=f"{path.parts[-3]}-{path.stem}"))
    return cases


@pytest.mark.parametrize("data", _success_cases())
def test_pipeline_testdata_matches_the_model(data: dict[str, Any]) -> None:
    model = MODELS[data["request"]["object"]]
    for item in data["response"]["items"]:
        parsed = model.model_validate(item | {"synced_at": BASE["synced_at"]})
        assert parsed.model_dump(mode="json", exclude={"synced_at"}) == item


def test_amounts_stay_exact() -> None:
    article = Article.model_validate(ARTICLE)
    assert article.price == Decimal("4.90")
    assert article.model_dump(mode="json")["price"] == "4.90"


@pytest.mark.parametrize(
    "change",
    [
        {"price": 4.9},
        {"price": 5},
        {"price": "NaN"},
        {"price": None},
        {"synced_at": "2026-11-28T10:00:00"},
        {"external_id": ""},
        {"source_system": "unknown"},
        {"extra": "x"},
    ],
)
def test_invalid_objects_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Article.model_validate(ARTICLE | change)


def test_missing_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Article.model_validate({k: v for k, v in ARTICLE.items() if k != "unit"})


def test_task_and_appointment() -> None:
    task = {"title": "T", "project": None, "assignee": None, "due_date": None, "status": "open"}
    assert Task.model_validate(BASE | task).title == "T"
    appointment = {
        "starts_at": "2026-12-01T09:00:00+01:00",
        "ends_at": "2026-12-01T10:00:00+01:00",
        "participants": ["support-1"],
        "location": None,
        "reference": None,
    }
    assert Appointment.model_validate(BASE | appointment).participants == ("support-1",)


def test_ticket_update_sends_only_set_fields() -> None:
    assert TicketUpdate(assignee=None).model_dump(exclude_unset=True) == {"assignee": None}
    for fields in ({}, {"status": None}, {"status": "unknown"}, {"assignee": ""}):
        with pytest.raises(ValidationError):
            TicketUpdate.model_validate(fields)


def test_ticket_draft_needs_a_subject() -> None:
    with pytest.raises(ValidationError):
        TicketDraft(subject="")


MESSAGE: dict[str, Any] = BASE | {
    "source_system": "mock-mail",
    "status": "received",
    "sender": "a@lieferanten.beispiel.test",
    "recipients": ["postfach@agent.beispiel.test"],
    "cc": [],
    "subject": "Rechnung",
    "text": "",
    "created_at": "2026-12-03T10:00:00Z",
    "thread_id": "M-8001",
    "in_reply_to": None,
    "bulk": False,
    "labels": [],
    "attachments": [
        {
            "name": "r.pdf",
            "media_type": "application/pdf",
            "size": 3,
            "sha256": "x",
            "content": "YWJj",
        }
    ],
}


def test_message_attachments_are_decoded_and_encoded_again() -> None:
    message = Message.model_validate(MESSAGE)
    assert message.attachments[0].content == b"abc"
    assert message.model_dump(mode="json")["attachments"][0]["content"] == "YWJj"
    listed = MESSAGE | {"attachments": [MESSAGE["attachments"][0] | {"content": None}]}
    assert Message.model_validate(listed).attachments[0].content is None


@pytest.mark.parametrize("content", ["", "a b", "@@@@", "YWJj\n", 3])
def test_invalid_file_content_is_rejected(content: object) -> None:
    attachment = MESSAGE["attachments"][0] | {"content": content}
    with pytest.raises(ValidationError):
        Message.model_validate(MESSAGE | {"attachments": [attachment]})


def test_files_are_limited_to_five_megabytes() -> None:
    FileUpload(name="a", media_type="b", content=b"x" * MAX_FILE_BYTES)
    with pytest.raises(ValidationError):
        FileUpload(name="a", media_type="b", content=b"x" * (MAX_FILE_BYTES + 1))


def test_document_draft_sends_strings_and_base64() -> None:
    draft = DocumentDraft.model_validate(
        {
            "number": "RE-1",
            "partner_id": "L-2003",
            "reference": None,
            "date": "2026-11-20",
            "due_date": "2026-12-20",
            "currency": "EUR",
            "net_total": "740.00",
            "tax_total": "140.60",
            "gross_total": "880.60",
            "account": "6800",
            "lines": [
                {"description": "Karton", "quantity": "400", "unit_price": "1.05", "tax_rate": "19"}
            ],
            "file": {"name": "r.xml", "media_type": "application/xml", "content": b"<x/>"},
        }
    )
    data = draft.model_dump(mode="json")
    assert data["net_total"] == "740.00"
    assert data["lines"][0]["quantity"] == "400"
    assert data["file"]["content"] == "PHgvPg=="
    with pytest.raises(ValidationError):
        DocumentDraft.model_validate(data | {"net_total": 740})
    # Lexware Office's contacts and categories are UUIDs (decision 0055).
    lexware = data | {
        "partner_id": "3637de31-7561-5fe2-998a-b9b279309108",
        "account": "a5f3c3a0-6800-4c6e-9d1e-000000006800",
    }
    assert DocumentDraft.model_validate(lexware).account == "a5f3c3a0-6800-4c6e-9d1e-000000006800"
    for field in ("partner_id", "account"):
        with pytest.raises(ValidationError):
            DocumentDraft.model_validate(data | {field: "a" * 65})


def test_message_draft_needs_recipients_subject_and_text() -> None:
    draft = {"recipients": ["a@b.test"], "subject": "S", "text": "T"}
    assert MessageDraft.model_validate(draft).cc == ()
    changes: list[dict[str, object]] = [
        {"recipients": []},
        {"subject": ""},
        {"text": ""},
        {"in_reply_to": ""},
    ]
    for fields in changes:
        with pytest.raises(ValidationError):
            MessageDraft.model_validate(draft | fields)
    with pytest.raises(ValidationError):
        MessageDraft.model_validate(draft | {"recipients": ["a@b.test"] * 21})


@pytest.mark.parametrize(
    "address",
    [
        "",
        "a",
        "a@b@c.test",
        "a b@c.test",
        "a@b.test\r\nBcc: x@y.test",
        "a@b.test,c@d.test",
        "Name <a@b.test>",
        "a;b@c.test",
    ],
)
def test_message_addresses_cannot_carry_more_than_one_plain_address(address: str) -> None:
    """A line break, a separator or a name could add recipients or headers in a mail system."""
    draft = {"recipients": ["a@b.test"], "subject": "S", "text": "T"}
    for field in ("recipients", "cc"):
        with pytest.raises(ValidationError):
            MessageDraft.model_validate(draft | {field: [address]})


def test_a_message_is_received_a_draft_or_sent() -> None:
    for status in ("received", "draft", "sent"):
        assert Message.model_validate(MESSAGE | {"status": status}).status == status
    with pytest.raises(ValidationError):
        Message.model_validate(MESSAGE | {"status": "deleted"})
    missing = {key: value for key, value in MESSAGE.items() if key != "bulk"}
    with pytest.raises(ValidationError):
        Message.model_validate(missing)


def test_text_comes_in_without_nul_characters() -> None:
    """The database stores none; nested objects and lists are cleaned, too."""
    raw = {
        "source_system": "mock-mail",
        "external_id": "M-1",
        "synced_at": "2026-12-13T08:00:00Z",
        "status": "received",
        "sender": "kunde\x00@beispiel.test",
        "recipients": ["a\x00@beispiel.test"],
        "cc": [],
        "subject": "Fra\x00ge",
        "text": "Wann\x00 kommt die Ware?",
        "created_at": "2026-12-13T08:00:00Z",
        "thread_id": None,
        "in_reply_to": None,
        "bulk": False,
        "labels": ["Rech\x00nungen"],
        "attachments": [
            {"name": "a\x00.pdf", "media_type": "application/pdf", "size": 1, "sha256": "x"}
            | {"content": None}
        ],
    }
    message = Message.model_validate(raw)
    assert "\x00" not in str(message.model_dump())
    assert (message.subject, message.recipients) == ("Frage", ("a@beispiel.test",))
    assert message.attachments[0].name == "a.pdf"
