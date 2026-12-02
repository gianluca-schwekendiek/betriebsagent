"""Knowledge: splitting, text extraction and the files source with its access file."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.knowledge.chunking import split_sections
from app.knowledge.extract import ExtractionError, extract_text
from app.knowledge.interface import ACCESS_FILE, FileSource, KnowledgeError

pytestmark = pytest.mark.anyio

DATA = Path(__file__).resolve().parents[3] / "data" / "knowledge"
SUPPORT: dict[str, Any] = {"roles": ["employee"], "areas": ["support"]}


def _folder(tmp_path: Path, files: dict[str, str], access: dict[str, Any]) -> FileSource:
    for name, content in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(content, encoding="utf-8")
    (tmp_path / ACCESS_FILE).write_text(json.dumps({"documents": access}), encoding="utf-8")
    return FileSource(tmp_path, 10_000)


# ----- splitting ----------------------------------------------------------------------


def test_sections_follow_headings_and_carry_their_path() -> None:
    text = (
        "# Handbuch\n\nEinleitung.\n\n## Rückgabe\n\nVierzehn Tage.\n\n### Fristen\n\nSieben Tage."
    )
    sections = split_sections("Doku", text, 1_000)
    assert [(s.heading, s.content) for s in sections] == [
        ("Doku > Handbuch", "Einleitung."),
        ("Doku > Handbuch > Rückgabe", "Vierzehn Tage."),
        ("Doku > Handbuch > Rückgabe > Fristen", "Sieben Tage."),
    ]


def test_long_text_is_packed_by_paragraph_and_never_lost() -> None:
    paragraphs = [f"Absatz {i} " + "x" * 30 for i in range(10)]
    sections = split_sections("Doku", "\n\n".join(paragraphs), 100)
    assert all(len(s.content) <= 100 for s in sections)
    assert " ".join(s.content.replace("\n\n", " ") for s in sections) == " ".join(paragraphs)
    long = split_sections("Doku", "y" * 250, 100)
    assert [len(s.content) for s in long] == [100, 100, 50]


def test_a_later_heading_of_the_same_level_replaces_the_previous_one() -> None:
    sections = split_sections("D", "## A\n\neins\n\n## B\n\nzwei", 100)
    assert [s.heading for s in sections] == ["D > A", "D > B"]


# ----- extraction ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("support/kulanzregeln.pdf", "Gutschriften bis 50 Euro netto"),
        ("finanzen/kontenrahmen-auszug.pdf", "Konto 6815"),
        ("finanzen/eingangsrechnungen-pruefung.docx", "## Abgleich mit der Bestellung"),
        ("leitung/preisstrategie-2027.docx", "Preiserhöhung"),
        ("oeffentlich/lieferbedingungen.md", "## Unvollständige Lieferung"),
    ],
)
def test_committed_documents_can_be_read(name: str, expected: str) -> None:
    path = DATA / name
    text = extract_text(path.suffix, path.read_bytes())
    # PDF text keeps the line breaks of the layout.
    assert expected in (text if path.suffix != ".pdf" else " ".join(text.split()))


@pytest.mark.parametrize(
    ("suffix", "data"),
    [(".pdf", b"no pdf"), (".docx", b"no zip"), (".md", b"\xff\xfe"), (".exe", b"")],
)
def test_broken_or_unsupported_files_raise(suffix: str, data: bytes) -> None:
    with pytest.raises(ExtractionError):
        extract_text(suffix, data)


# ----- files source -------------------------------------------------------------------


async def test_only_files_in_the_access_file_are_shared(tmp_path: Path) -> None:
    source = _folder(
        tmp_path,
        {"a.md": "# A", "geheim.md": "# Geheim", "b.txt": "x"},
        {"a.md": {"public": True}, "b.txt": {"public": True}, "fehlt.md": {"public": True}},
    )
    changes = await source.changes_since(None, {})
    assert changes.external_ids == ("a.md",)
    assert await source.fetch("geheim.md") is None
    assert await source.fetch("b.txt") is None


@pytest.mark.parametrize("name", ["../draussen.md", "/etc/passwd.md", "unter/../../draussen.md"])
async def test_paths_outside_the_folder_are_never_read(tmp_path: Path, name: str) -> None:
    inner = tmp_path / "inner"
    inner.mkdir()
    (tmp_path / "draussen.md").write_text("# Draußen", encoding="utf-8")
    source = _folder(inner, {}, {name: {"public": True}})
    assert (await source.changes_since(None, {})).external_ids == ()
    assert await source.fetch(name) is None


async def test_changes_deletions_and_revoked_rights(tmp_path: Path) -> None:
    source = _folder(tmp_path, {"a.md": "eins", "b.md": "zwei"}, {"a.md": SUPPORT, "b.md": SUPPORT})
    first = await source.changes_since(None, {})
    assert first.external_ids == ("a.md", "b.md")
    known = {name: doc.version for name in first.external_ids if (doc := await source.fetch(name))}
    assert (await source.changes_since(None, known)).external_ids == ()

    (tmp_path / "a.md").write_text("eins, geändert", encoding="utf-8")
    assert (await source.changes_since(None, known)).external_ids == ("a.md",)

    # A changed right is a change as well; removing the entry deletes the document.
    _folder(tmp_path, {}, {"a.md": {"roles": ["management"], "areas": ["support"]}})
    assert (await source.changes_since(None, known)).external_ids == ("a.md",)
    assert await source.deletions_since(None, known) == ["b.md"]


async def test_text_and_version_of_a_fetched_document(tmp_path: Path) -> None:
    source = _folder(
        tmp_path, {"ordner/rueck-gabe.md": "# Titel\n\nText"}, {"ordner/rueck-gabe.md": SUPPORT}
    )
    document = await source.fetch("ordner/rueck-gabe.md")
    assert document is not None
    assert (document.title, document.text) == ("rueck gabe", "# Titel\n\nText")
    assert (document.access.roles, document.access.areas, document.access.public) == (
        ("employee",),
        ("support",),
        False,
    )
    unchanged = await source.changes_since(None, {"ordner/rueck-gabe.md": document.version})
    assert unchanged.external_ids == ()


@pytest.mark.parametrize(
    "access",
    [
        {"a.md": {}},
        {"a.md": {"roles": ["employee"]}},
        {"a.md": {"public": "ja"}},
        {"a.md": {"public": True, "owner": "x"}},
        {"a.md": {"roles": "employee", "areas": ["support"]}},
    ],
)
async def test_invalid_access_entries_stop_the_source(
    tmp_path: Path, access: dict[str, Any]
) -> None:
    source = _folder(tmp_path, {"a.md": "x"}, access)
    with pytest.raises(KnowledgeError):
        await source.changes_since(None, {})


async def test_the_committed_access_file_shares_everything_except_the_draft() -> None:
    source = FileSource(DATA, 5_000_000)
    names = set((await source.changes_since(None, {})).external_ids)
    assert len(names) == 13
    assert "entwuerfe/preisliste-entwurf.md" not in names


async def test_too_large_files_are_skipped(tmp_path: Path) -> None:
    source = _folder(tmp_path, {"a.md": "x" * 20_000}, {"a.md": {"public": True}})
    assert (await source.changes_since(None, {})).external_ids == ()
