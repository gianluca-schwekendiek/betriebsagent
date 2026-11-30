"""Canonical models: strict validation, and the pipeline test data matches them."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.connectors.canonical import (
    Appointment,
    Article,
    CanonicalBase,
    Contact,
    Document,
    Task,
    Ticket,
    TicketDraft,
    TicketUpdate,
)

PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"
MODELS: dict[str, type[CanonicalBase]] = {
    model.object_name: model for model in (Contact, Article, Document, Ticket, Task, Appointment)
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
