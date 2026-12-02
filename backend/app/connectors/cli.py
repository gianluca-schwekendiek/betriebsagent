"""Read access for humans: `python -m app.connectors.cli <command>`.

There are no write commands: external writes run only after an approval. Results go to stdout,
messages and logs to stderr.

Exit codes: 0 done, 1 connector error, 2 invalid input.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from typing import get_args

from app.connectors.interface import (
    CanonicalBase,
    ConnectorError,
    SourceSystem,
    SystemReader,
    open_reader,
)
from app.core.logging import configure_logging
from app.core.settings import get_settings

GET_COMMANDS = ("get-contact", "get-article", "get-document", "get-ticket")


def _print_json(value: object) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


async def _read(
    reader: SystemReader, args: argparse.Namespace
) -> CanonicalBase | Sequence[CanonicalBase]:
    match args.command:
        case "get-contact":
            return await reader.get_contact(args.system, args.external_id)
        case "get-article":
            return await reader.get_article(args.system, args.external_id)
        case "get-document":
            return await reader.get_document(args.system, args.external_id)
        case "get-ticket":
            return await reader.get_ticket(args.system, args.external_id)
        case _:
            return await reader.search_contacts(args.system, args.query, args.limit)


async def _run(args: argparse.Namespace) -> int:
    async with open_reader(get_settings()) as reader:
        result = await _read(reader, args)
    if isinstance(result, CanonicalBase):
        _print_json(result.model_dump(mode="json"))
    else:
        _print_json([item.model_dump(mode="json") for item in result])
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.connectors.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str) -> argparse.ArgumentParser:
        command = sub.add_parser(name)
        command.add_argument("--system", required=True, choices=get_args(SourceSystem))
        return command

    for name in GET_COMMANDS:
        add(name).add_argument("external_id")

    search = add("search-contacts")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    configure_logging()
    args = _parser().parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except ConnectorError as exc:
        sys.stderr.write(f"error: {type(exc).__name__}: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
