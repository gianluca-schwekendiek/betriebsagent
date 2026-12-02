"""Splits text into sections along Markdown headings and paragraphs, without a library."""

import re
from dataclasses import dataclass
from typing import Final

_HEADING: Final = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_HEADING_MAX: Final = 300


@dataclass(frozen=True, slots=True)
class Section:
    heading: str
    content: str


def _flush(heading: str, paragraphs: list[str], max_chars: int) -> list[Section]:
    """Packs whole paragraphs up to max_chars; only a single longer paragraph is cut."""
    sections: list[Section] = []
    current = ""
    for paragraph in paragraphs:
        rest = paragraph
        while len(rest) > max_chars:
            if current:
                sections.append(Section(heading, current))
                current = ""
            sections.append(Section(heading, rest[:max_chars]))
            rest = rest[max_chars:]
        if current and len(current) + 2 + len(rest) > max_chars:
            sections.append(Section(heading, current))
            current = ""
        current = f"{current}\n\n{rest}" if current else rest
    if current:
        sections.append(Section(heading, current))
    return sections


def split_sections(title: str, text: str, max_chars: int) -> list[Section]:
    """Every section carries its heading path, for example "Handbuch > Rückgabe > Fristen"."""
    path: list[tuple[int, str]] = []
    paragraphs: list[str] = []
    sections: list[Section] = []

    def heading() -> str:
        return " > ".join([title, *(name for _, name in path)])[:_HEADING_MAX]

    block: list[str] = []
    for line in [*text.splitlines(), ""]:
        match = _HEADING.match(line)
        if match is None and line.strip():
            block.append(line.strip())
            continue
        if block:
            paragraphs.append(" ".join(block))
            block = []
        if match is not None:
            sections.extend(_flush(heading(), paragraphs, max_chars))
            paragraphs = []
            level = len(match.group(1))
            path = [(lvl, name) for lvl, name in path if lvl < level]
            path.append((level, match.group(2)))
    sections.extend(_flush(heading(), paragraphs, max_chars))
    return sections
