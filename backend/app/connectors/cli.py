"""Connector access for humans: `python -m app.connectors.cli <command>`.

Write commands only show the planned change unless `--confirm` is given. This is the only way to
write until milestone 3 (decision 0019). Results go to stdout, messages and logs to stderr.

Exit codes: 0 done, 1 connector error, 2 invalid input or not confirmed.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from typing import Any, get_args

from pydantic import ValidationError

from app.connectors.canonical import TicketStatus, Urgency
from app.connectors.interface import (
    CanonicalBase,
    ConnectorError,
    SourceSystem,
    SystemConnector,
    Ticket,
    TicketDraft,
    TicketUpdate,
    open_connector,
)
from app.core.logging import configure_logging
from app.core.settings import get_settings

# A string is the text of a new comment.
type Change = TicketDraft | TicketUpdate | str

READ_COMMANDS = ("get-contact", "get-article", "get-document", "get-ticket")


def _print_json(value: object) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _message(text: str) -> None:
    sys.stderr.write(text + "\n")


def _build_change(args: argparse.Namespace) -> Change | None:
    """Return the planned change, or None for read commands."""
    if args.command == "create-ticket":
        return TicketDraft(
            subject=args.subject,
            description=args.description,
            category=args.category,
            urgency=args.urgency,
            contact_id=args.contact_id,
        )
    if args.command == "comment-ticket":
        return str(args.text)
    if args.command == "update-ticket":
        fields: dict[str, Any] = {}
        if args.status is not None:
            fields["status"] = args.status
        if args.unassign or args.assignee is not None:
            fields["assignee"] = args.assignee
        return TicketUpdate.model_validate(fields)
    return None


def _show_plan(args: argparse.Namespace, change: Change) -> None:
    fields = (
        {"text": change}
        if isinstance(change, str)
        else change.model_dump(mode="json", exclude_unset=isinstance(change, TicketUpdate))
    )
    _print_json(
        {
            "command": args.command,
            "system": args.system,
            "external_id": getattr(args, "external_id", None),
            "change": fields,
        }
    )
    _message("nothing written; repeat the command with --confirm to write")


async def _read(
    connector: SystemConnector, args: argparse.Namespace
) -> CanonicalBase | Sequence[CanonicalBase]:
    match args.command:
        case "get-contact":
            return await connector.get_contact(args.system, args.external_id)
        case "get-article":
            return await connector.get_article(args.system, args.external_id)
        case "get-document":
            return await connector.get_document(args.system, args.external_id)
        case "get-ticket":
            return await connector.get_ticket(args.system, args.external_id)
        case _:
            return await connector.search_contacts(args.system, args.query, args.limit)


async def _write(connector: SystemConnector, args: argparse.Namespace, change: Change) -> Ticket:
    match change:
        case TicketDraft():
            return await connector.create_ticket(args.system, change)
        case TicketUpdate():
            return await connector.update_ticket(args.system, args.external_id, change)
        case str():
            return await connector.comment_ticket(args.system, args.external_id, change)


async def _run(args: argparse.Namespace, change: Change | None) -> int:
    async with open_connector(get_settings()) as connector:
        result = (
            await _read(connector, args)
            if change is None
            else await _write(connector, args, change)
        )
    if isinstance(result, CanonicalBase):
        _print_json(result.model_dump(mode="json"))
    else:
        _print_json([item.model_dump(mode="json") for item in result])
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.connectors.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, *, with_id: bool = True, write: bool = False) -> argparse.ArgumentParser:
        command = sub.add_parser(name)
        command.add_argument("--system", required=True, choices=get_args(SourceSystem))
        if with_id:
            command.add_argument("external_id")
        if write:
            command.add_argument("--confirm", action="store_true", help="really write")
        return command

    for name in READ_COMMANDS:
        add(name)

    search = add("search-contacts", with_id=False)
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)

    create = add("create-ticket", with_id=False, write=True)
    create.add_argument("--subject", required=True)
    create.add_argument("--description", default="")
    create.add_argument("--category", default="general")
    create.add_argument("--urgency", choices=get_args(Urgency), default="normal")
    create.add_argument("--contact-id")

    comment = add("comment-ticket", write=True)
    comment.add_argument("--text", required=True)

    update = add("update-ticket", write=True)
    update.add_argument("--status", choices=get_args(TicketStatus))
    assignment = update.add_mutually_exclusive_group()
    assignment.add_argument("--assignee")
    assignment.add_argument("--unassign", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    configure_logging()
    args = _parser().parse_args(argv)
    try:
        change = _build_change(args)
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_url=False):
            location = ".".join(str(part) for part in error["loc"])
            _message(f"invalid input: {location} {error['msg']}".replace("  ", " "))
        return 2
    if change is not None and not args.confirm:
        _show_plan(args, change)
        return 2
    try:
        return asyncio.run(_run(args, change))
    except ConnectorError as exc:
        _message(f"error: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
