"""Sync and search from the command line: `python -m app.knowledge.cli sync | search`.

Calls no model: the sync stores documents and chunks; the API adds the embeddings. The search here
uses full text only. Prints titles and headings, never chunk content.

`sync --folder PATH --name NAME` indexes another folder as its own source, for the acceptance test.

Exit codes: 0 done, 1 a source failed or a document could not be read, 2 invalid arguments.
"""

import argparse
import asyncio
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from app.core.db import Database, database_url
from app.core.settings import get_settings
from app.knowledge.interface import (
    MAIL_SOURCES,
    TICKET_SOURCES,
    FileSource,
    KnowledgeService,
    KnowledgeSource,
    Reader,
    file_source,
    mail_source,
    ticket_source,
)

_NAME = re.compile(r"^[a-z_]{1,32}$")
# The source name of each ticket system, for --source.
_TICKET_SYSTEMS = {source: system for system, source in TICKET_SOURCES.items()}
_MAIL_SYSTEMS = {source: system for system, source in MAIL_SOURCES.items()}


async def _sync(source_of: Callable[[Database], KnowledgeSource]) -> int:
    """`source_of` gets the database: a mail source leaves out erased senders (decision 0060)."""
    settings = get_settings()
    db = Database(database_url(settings))
    try:
        report = await KnowledgeService(db, settings, None).sync(source_of(db))
    finally:
        await db.dispose()
    sys.stdout.write(
        f"source: {report.source}\nupdated: {report.updated}\ndeleted: {report.deleted}\n"
        f"failed: {report.failed}\nresult: {report.code or 'ok'}\n"
    )
    return 0 if report.code is None else 1


async def _search(query: str, roles: list[str], areas: list[str], external: bool) -> int:
    settings = get_settings()
    db = Database(database_url(settings))
    reader = Reader(roles=tuple(roles), areas=tuple(areas), external=external)
    try:
        hits = await KnowledgeService(db, settings, None).search(query, reader)
    finally:
        await db.dispose()
    for hit in hits:
        sys.stdout.write(f"{hit.source}:{hit.external_id} | {hit.heading}\n")
    sys.stdout.write(f"hits: {len(hits)}\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.knowledge.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    sync = commands.add_parser("sync", help="sync one source once")
    # The tickets of Jira and Zammad only while they are connected; otherwise the run fails and
    # deletes nothing (08.12.2026).
    # Mailboxes likewise only while they are set up (decision 0060).
    sync.add_argument(
        "--source", choices=["files", *_TICKET_SYSTEMS, *_MAIL_SYSTEMS], default="files"
    )
    sync.add_argument("--folder", type=Path, help="another folder, only with --name")
    sync.add_argument("--name", help="source name for --folder, lower case letters and _")
    search = commands.add_parser("search", help="full-text search as a reader")
    search.add_argument("query")
    search.add_argument("--role", action="append", default=[], dest="roles")
    search.add_argument("--area", action="append", default=[], dest="areas")
    search.add_argument("--external", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "sync":
        settings = get_settings()
        if args.folder is None and args.name is None:
            if args.source in _MAIL_SYSTEMS:
                system = _MAIL_SYSTEMS[args.source]
                return asyncio.run(_sync(lambda db: mail_source(settings, system, None, db)))
            source: KnowledgeSource = file_source(settings)
            if args.source in _TICKET_SYSTEMS:
                source = ticket_source(settings, _TICKET_SYSTEMS[args.source])
            return asyncio.run(_sync(lambda _db: source))
        if (
            args.folder is None
            or args.name is None
            or not _NAME.match(args.name)
            or args.name in {"files", *_TICKET_SYSTEMS, *_MAIL_SYSTEMS}
        ):
            sys.stderr.write("--folder and --name belong together; the name must be new\n")
            return 2
        folder = FileSource(args.folder, settings.knowledge_max_file_bytes, args.name)
        return asyncio.run(_sync(lambda _db: folder))
    return asyncio.run(_search(args.query, args.roles, args.areas, args.external))


if __name__ == "__main__":
    sys.exit(main())
