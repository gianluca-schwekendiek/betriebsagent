"""Creates the fictional PDF and DOCX documents in data/knowledge (test data only).

Usage: docker compose run --rm dev knowledge-files. The output is committed; run it again only
after changing the texts below. reportlab writes invariant files, so the PDFs stay the same.
"""

import datetime as dt
import io
import zipfile
from pathlib import Path
from typing import Final

import docx
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate

ROOT: Final = Path(__file__).resolve().parents[2] / "data" / "knowledge"
FIXED_TIME: Final = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)

# (path, title, [(heading, paragraphs)])
Document = tuple[str, str, list[tuple[str, list[str]]]]

PDFS: Final[list[Document]] = [
    (
        "support/kulanzregeln.pdf",
        "Kulanzregeln im Support",
        [
            (
                "Gutschriften",
                [
                    "Der Support darf Gutschriften bis 50 Euro netto ohne Rückfrage erteilen.",
                    "Höhere Beträge gibt die Teamleitung frei.",
                ],
            ),
            (
                "Ersatzlieferungen",
                [
                    "Bei fehlender Ware liefern wir nach, ohne den Kunden zur Rücksendung"
                    " von Teillieferungen aufzufordern.",
                ],
            ),
        ],
    ),
    (
        "finanzen/kontenrahmen-auszug.pdf",
        "Auszug Kontenrahmen",
        [
            (
                "Aufwandskonten",
                [
                    "Bürobedarf bucht die Buchhaltung auf das Konto 6815.",
                    "Porto und Versandkosten gehen auf das Konto 6800.",
                ],
            ),
        ],
    ),
]

DOCXS: Final[list[Document]] = [
    (
        "finanzen/eingangsrechnungen-pruefung.docx",
        "Prüfung von Eingangsrechnungen",
        [
            (
                "Pflichtangaben",
                [
                    "Jede Eingangsrechnung braucht Rechnungsnummer, Leistungsdatum, Steuernummer"
                    " oder USt-ID des Lieferanten und den ausgewiesenen Steuerbetrag.",
                ],
            ),
            (
                "Abgleich mit der Bestellung",
                [
                    "Die Buchhaltung vergleicht Menge und Preis mit der Bestellung. Weicht der"
                    " Betrag um mehr als zwei Prozent ab, klärt sie das mit dem Einkauf.",
                ],
            ),
        ],
    ),
    (
        "leitung/preisstrategie-2027.docx",
        "Preisstrategie 2027",
        [
            (
                "Ziel",
                [
                    "Vertraulich, nur für die Leitung. Für 2027 planen wir eine Preiserhöhung"
                    " bei Kopierpapier um drei Prozent zum ersten April.",
                ],
            ),
        ],
    ),
]


def _pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    styles = getSampleStyleSheet()
    story = [Paragraph(title, styles["Title"])]
    for heading, paragraphs in sections:
        story.append(Paragraph(heading, styles["Heading2"]))
        story.extend(Paragraph(text, styles["BodyText"]) for text in paragraphs)
    SimpleDocTemplate(str(path), pagesize=A4, title=title, invariant=True).build(story)


def _fixed_zip(data: bytes) -> bytes:
    """The same entries with a fixed date, so the file only changes when its content does."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME.timetuple()[:6])
            fixed.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(fixed, source.read(info.filename))
    return out.getvalue()


def _docx(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    document = docx.Document()
    properties = document.core_properties
    properties.title = title
    properties.created = properties.modified = FIXED_TIME
    properties.revision = 1
    document.add_heading(title, level=1)
    for heading, paragraphs in sections:
        document.add_heading(heading, level=2)
        for text in paragraphs:
            document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    path.write_bytes(_fixed_zip(buffer.getvalue()))


def main() -> None:
    for name, title, sections in PDFS:
        _pdf(ROOT / name, title, sections)
    for name, title, sections in DOCXS:
        _docx(ROOT / name, title, sections)


if __name__ == "__main__":
    main()
