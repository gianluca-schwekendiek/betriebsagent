"""The knowledge page through Caddy (decision 0047): visible by rights, articles editable by area
and indexed at once."""

import uuid
from typing import Any

from tests.e2e.support import TestUser, run_cli

SUPPORT = {"public": False, "roles": ["employee", "management"], "areas": ["support"]}


def _search(query: str, *rights: str) -> str:
    """The knowledge search with the rights of a reader, full text only (no model)."""
    return run_cli("app.knowledge.cli", "search", query, *rights)


def test_articles_are_shown_by_rights_and_changed_by_their_area() -> None:
    # Letters only: the full-text parser splits hex like "079e5d…" into a number ("079e5") and
    # a word, and the search, which joins words with OR, then also found the old text by its title.
    marker = "".join(chr(ord("a") + int(digit, 16)) for digit in uuid.uuid4().hex[:12])
    management = TestUser()
    management.create_and_sign_in(role="management")
    employee = TestUser()
    employee.create_and_sign_in(role="employee", area="support")
    accounting = TestUser()
    accounting.create_and_sign_in(role="accounting", area="finance")

    created: dict[str, Any] = management.post(
        "/api/knowledge/articles",
        {"title": f"E2E {marker}", "text": f"Stufe eins {marker}alpha.", **SUPPORT},
    )
    article_id = created["id"]
    try:
        listed = employee.get("/api/knowledge/documents?source=articles")
        mine = [d for d in listed["documents"] if d["external_id"] == article_id]
        assert [(d["title"], d["editable"]) for d in mine] == [(f"E2E {marker}", True)]
        hidden = accounting.http.get(f"/api/knowledge/documents/articles/{article_id}")
        assert hidden.status_code == 404
        assert accounting.http.post(
            f"/api/knowledge/articles/{article_id}",
            json={"title": "x", "text": "y", "expected_version": 1},
            headers={"X-CSRF-Token": accounting.get("/api/auth/session")["csrf_token"]},
        ).status_code in {403, 404}

        edited: dict[str, Any] = employee.post(
            f"/api/knowledge/articles/{article_id}",
            {"title": f"E2E {marker}", "text": f"Stufe zwei {marker}beta.", "expected_version": 1},
        )
        assert edited["version"] == 2
        # Indexed at once: the search finds the new words, only with the rights of the area.
        assert f"articles:{article_id}" in _search(
            f"{marker}beta", "--role", "employee", "--area", "support"
        )
        assert "hits: 0" in _search(f"{marker}beta", "--role", "accounting", "--area", "finance")
        assert "hits: 0" in _search(f"{marker}alpha", "--role", "employee", "--area", "support")
    finally:
        version = management.get(f"/api/knowledge/documents/articles/{article_id}")["article"][
            "version"
        ]
        csrf = management.get("/api/auth/session")["csrf_token"]
        archived = management.http.post(
            f"/api/knowledge/articles/{article_id}/archive",
            json={"expected_version": version},
            headers={"X-CSRF-Token": csrf},
        )
        assert archived.status_code == 204
    assert employee.http.get(f"/api/knowledge/documents/articles/{article_id}").status_code == 404
