"""Acceptance of milestone 4: after a sync run, changed and deleted documents are right, and a role
without the right finds nothing.

Usage: python -m tests.knowledge_acceptance.phases <prepare|change|verify>, with E2E_RUN_ID set to
32 hexadecimal digits, in the e2e service. Between the phases, the API syncs the folder
`/knowledge-test/<run>` as the source "acceptance" (sequence in CLAUDE.md). The search runs like in
the API, with the access filter in the query; it uses full text, so no model is needed.
"""

import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Final

from sqlalchemy import select

from app.core.db import Database, database_url
from app.core.settings import Settings
from app.knowledge.interface import ACCESS_FILE, KnowledgeService, Reader
from app.knowledge.models import Document

ROOT: Final = Path("/knowledge-test")
SOURCE: Final = "acceptance"
PHASES: Final = ("prepare", "change", "verify")
SUPPORT: Final = Reader(roles=("employee",), areas=("support",))
ACCOUNTING: Final = Reader(roles=("accounting",), areas=("finance",))
MANAGEMENT: Final = Reader(roles=("management",), areas=("finance", "support"))
CALLER: Final = Reader(roles=(), areas=(), external=True)


def _check(condition: object, message: str) -> None:
    """Not `assert`: these checks must also run with python -O."""
    if not condition:
        raise SystemExit(f"FAILED: {message}")


class Run:
    def __init__(self, run_id: str) -> None:
        self.folder = ROOT / run_id
        # Letters only: one word for the German full-text search, unique per run.
        letters = "".join(chr(ord("a") + int(c, 16)) for c in run_id[:12])
        self.word = {name: f"pruef{name}{letters}" for name in ("alt", "neu", "support", "finanz")}

    def _write(self, files: dict[str, str], access: dict[str, dict[str, object]]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (self.folder / name).write_text(content, encoding="utf-8")
        payload = {"documents": access}
        (self.folder / ACCESS_FILE).write_text(json.dumps(payload), encoding="utf-8")

    async def _titles(self, word: str, reader: Reader) -> set[str]:
        settings = Settings()
        db = Database(database_url(settings))
        try:
            hits = await KnowledgeService(db, settings, None).search(word, reader)
        finally:
            await db.dispose()
        return {hit.external_id for hit in hits if hit.source == SOURCE}

    async def _documents(self) -> dict[str, tuple[str, ...]]:
        settings = Settings()
        db = Database(database_url(settings))
        try:
            async with db.transaction() as s:
                rows = await s.execute(
                    select(Document.external_id, Document.roles).where(Document.source == SOURCE)
                )
                return {name: tuple(roles) for name, roles in rows}
        finally:
            await db.dispose()

    def prepare(self) -> None:
        self._write(
            {
                "oeffentlich.md": f"# Öffentlich\n\nDas Kennwort lautet {self.word['alt']}.",
                "support.md": f"# Support\n\nIntern: {self.word['support']}.",
                "finanzen.md": f"# Finanzen\n\nVertraulich: {self.word['finanz']}.",
            },
            {
                "oeffentlich.md": {"public": True},
                "support.md": {"roles": ["employee", "management"], "areas": ["support"]},
                "finanzen.md": {"roles": ["accounting", "management"], "areas": ["finance"]},
            },
        )
        sys.stdout.write(f"prepared {self.folder}\n")

    async def change(self) -> None:
        documents = await self._documents()
        _check(
            set(documents) == {"oeffentlich.md", "support.md", "finanzen.md"},
            f"indexed: {documents}",
        )
        _check(await self._titles(self.word["alt"], CALLER) == {"oeffentlich.md"}, "public text")
        _check(await self._titles(self.word["support"], SUPPORT) == {"support.md"}, "support text")
        _check(
            await self._titles(self.word["finanz"], ACCOUNTING) == {"finanzen.md"}, "finance text"
        )
        # Change one text, delete one file, take a right away.
        (self.folder / "support.md").unlink()
        self._write(
            {"oeffentlich.md": f"# Öffentlich\n\nDas Kennwort lautet jetzt {self.word['neu']}."},
            {
                "oeffentlich.md": {"public": True},
                "support.md": {"roles": ["employee", "management"], "areas": ["support"]},
                "finanzen.md": {"roles": ["management"], "areas": ["finance"]},
            },
        )
        sys.stdout.write("initial index ok; changed, deleted and revoked\n")

    async def verify(self) -> None:
        documents = await self._documents()
        _check(
            set(documents) == {"oeffentlich.md", "finanzen.md"},
            f"deleted file still indexed: {documents}",
        )
        _check(documents["finanzen.md"] == ("management",), "changed right not taken over")
        _check(
            await self._titles(self.word["neu"], CALLER) == {"oeffentlich.md"}, "new text not found"
        )
        _check(await self._titles(self.word["alt"], MANAGEMENT) == set(), "old text still found")
        _check(
            await self._titles(self.word["support"], MANAGEMENT) == set(),
            "deleted text still found",
        )
        # A role without the right finds nothing; the role that keeps it still does.
        for reader in (ACCOUNTING, SUPPORT, CALLER):
            _check(await self._titles(self.word["finanz"], reader) == set(), f"found by {reader}")
        _check(await self._titles(self.word["finanz"], MANAGEMENT) == {"finanzen.md"}, "management")
        sys.stdout.write(
            "changed and deleted documents are right; a role without the right finds nothing\n"
        )


def main() -> int:
    phase, run_id = sys.argv[1], os.environ.get("E2E_RUN_ID", "")
    _check(phase in PHASES, f"phase must be one of {', '.join(PHASES)}")
    _check(re.fullmatch(r"[0-9a-f]{32}", run_id), "E2E_RUN_ID must be 32 hexadecimal digits")
    run = Run(run_id)
    match phase:
        case "prepare":
            run.prepare()
        case "change":
            asyncio.run(run.change())
        case _:
            asyncio.run(run.verify())
    return 0


if __name__ == "__main__":
    sys.exit(main())
