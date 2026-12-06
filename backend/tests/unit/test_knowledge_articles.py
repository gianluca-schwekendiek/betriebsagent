"""Rights and checks of articles written in the interface (decision 0047)."""

import re
import uuid

import pytest

from app.core.settings import Settings
from app.knowledge.articles import checked_text, checked_title, may_read
from app.knowledge.interface import (
    AccessTags,
    Editor,
    InvalidArticleError,
    Reader,
    checked_access,
    may_edit_text,
    may_manage,
)

SUPPORT = AccessTags(public=False, roles=("employee", "management"), areas=("support",))
FINANCE = AccessTags(public=False, roles=("accounting", "management"), areas=("finance",))
PUBLIC = AccessTags(public=True, roles=(), areas=())


def _editor(roles: tuple[str, ...], areas: tuple[str, ...]) -> Editor:
    return Editor(user_id=uuid.uuid4(), roles=roles, areas=areas)


EMPLOYEE = _editor(("employee",), ("support",))
ACCOUNTING = _editor(("accounting",), ("finance",))
MANAGEMENT = _editor(("management",), ("support", "finance"))
ADMIN_ONLY = _editor(("admin",), ("support",))


@pytest.mark.parametrize(
    ("editor", "access", "allowed"),
    [
        (EMPLOYEE, SUPPORT, True),
        (EMPLOYEE, FINANCE, False),
        (ACCOUNTING, FINANCE, True),
        (ACCOUNTING, SUPPORT, False),
        (MANAGEMENT, SUPPORT, True),
        (MANAGEMENT, FINANCE, True),
        # Public articles: only management, though everyone reads them.
        (EMPLOYEE, PUBLIC, False),
        (MANAGEMENT, PUBLIC, True),
        # The role admin changes settings, not knowledge.
        (ADMIN_ONLY, SUPPORT, False),
    ],
)
def test_the_text_is_changed_by_those_who_see_it_in_its_area(
    editor: Editor, access: AccessTags, *, allowed: bool
) -> None:
    assert may_edit_text(editor, access) is allowed


def test_only_management_manages_articles() -> None:
    assert may_manage(MANAGEMENT)
    assert not any(may_manage(e) for e in (EMPLOYEE, ACCOUNTING, ADMIN_ONLY))


def test_callers_read_only_public_articles() -> None:
    caller = Reader(roles=("management",), areas=("support",), external=True)
    assert may_read(caller, PUBLIC)
    assert not may_read(caller, SUPPORT)
    assert may_read(EMPLOYEE.reader, SUPPORT)
    assert not may_read(EMPLOYEE.reader, FINANCE)


def test_rights_are_public_or_a_known_role_and_area() -> None:
    assert checked_access(public=True, roles=["employee"], areas=["support"]) == PUBLIC
    tags = checked_access(public=False, roles=["management", "employee"], areas=["support"])
    assert tags == AccessTags(public=False, roles=("employee", "management"), areas=("support",))
    for roles, areas in ((["employee"], []), ([], ["support"]), (["chef"], ["support"])):
        with pytest.raises(InvalidArticleError):
            checked_access(public=False, roles=roles, areas=areas)
    with pytest.raises(InvalidArticleError):
        checked_access(public=False, roles=["employee"], areas=["vertrieb"])


def test_title_and_text_are_checked() -> None:
    settings = Settings(app_env="test", knowledge_article_max_chars=20)
    assert checked_title("  Rückgabe  ") == "Rückgabe"
    assert checked_text("# A\r\n\ttext ", settings) == "# A\n\ttext"
    for title in ("", "   ", "x" * 301, "Zeile\nzwei"):
        with pytest.raises(InvalidArticleError):
            checked_title(title)
    for text in ("", "x" * 21, "Steuer\x07zeichen"):
        with pytest.raises(InvalidArticleError):
            checked_text(text, settings)


# Zero-width space, right-to-left override, a tag character, a variation selector, a private
# character and a line separator: none of them is visible on the page.
@pytest.mark.parametrize("char", ["\u200b", "\u202e", "\U000e0041", "\ufe0f", "\ue000", "\u2028"])
def test_invisible_characters_are_refused_with_their_place(char: str) -> None:
    settings = Settings(app_env="test")
    code = f"U+{ord(char):04X}"
    with pytest.raises(
        InvalidArticleError, match=re.escape(f"Titel: unsichtbares Zeichen {code} an Stelle 3")
    ):
        checked_title(f"Ab{char}c")
    with pytest.raises(
        InvalidArticleError, match=re.escape(f"Text: unsichtbares Zeichen {code} an Stelle 6")
    ):
        checked_text(f"Ein\nA{char}b", settings)


def test_visible_special_characters_stay_allowed() -> None:
    settings = Settings(app_env="test")
    # Line breaks, tabs, a no-break space and umlauts are visible or layout.
    text = "Preis:\u00a05\u00a0%\n\tÄnderung ß"
    assert checked_text(text, settings) == text
    assert checked_title("Rückgabe\u00a0und Umtausch") == "Rückgabe\u00a0und Umtausch"
