"""Plain text from Markdown, PDF and DOCX, with Markdown headings for sections."""

import io
import re
from typing import Final

import docx
from pypdf import PdfReader

SUPPORTED: Final = frozenset({".md", ".pdf", ".docx"})
_HEADING_STYLE: Final = re.compile(r"^Heading (\d)$")


class ExtractionError(Exception):
    """The file cannot be read. Names the file type, never content."""


def _pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # pypdf raises many types for broken files
        raise ExtractionError("pdf") from exc
    return "\n\n".join(page.strip() for page in pages if page.strip())


def _docx(data: bytes) -> str:
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # broken archive or XML
        raise ExtractionError("docx") from exc
    lines: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = paragraph.style.name if paragraph.style is not None else ""
        match = _HEADING_STYLE.match(style or "")
        lines.append(f"{'#' * int(match.group(1))} {text}" if match else text)
    return "\n\n".join(lines)


def extract_text(suffix: str, data: bytes) -> str:
    """Raises ExtractionError for unsupported or broken files."""
    match suffix:
        case ".md":
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ExtractionError("md") from exc
        case ".pdf":
            return _pdf(data)
        case ".docx":
            return _docx(data)
        case _:
            raise ExtractionError("unsupported")
