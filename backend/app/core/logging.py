"""Logs as one JSON object per line, from the standard library (milestone 9).

The modules log identifiers and error types, no content. Uvicorn starts its access lines and its
WebSocket lines with the client address; the formatter leaves the address out, and with it the
query string of the path. Uvicorn reads the same formatter from `logging.json` (`--log-config`).
"""

import json
import logging
from datetime import UTC, datetime
from typing import override

# Uvicorn's lines that begin with the client address, such as '%s - "%s %s HTTP/%s" %d'.
_CLIENT_PREFIX = "%s - "


class JsonFormatter(logging.Formatter):
    """Time in UTC, level, logger and message; the traceback too, if there is one."""

    @override
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": _message(record),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            entry["stack"] = self.formatStack(record.stack_info)
        return json.dumps(entry, ensure_ascii=False)


def _message(record: logging.LogRecord) -> str:
    args = record.args
    if not (
        record.name.startswith("uvicorn")
        and isinstance(record.msg, str)
        and record.msg.startswith(_CLIENT_PREFIX + '"')
        and isinstance(args, tuple)
        and args
    ):
        return record.getMessage()
    text = record.msg.removeprefix(_CLIENT_PREFIX)
    try:
        return text % tuple(_path_only(arg) for arg in args[1:])
    except TypeError, ValueError:
        # Never fall back to the arguments: the first one is the address.
        return text


def _path_only(value: object) -> object:
    """A path without its query string, which may hold what someone searched for."""
    if isinstance(value, str) and value.startswith("/"):
        return value.split("?", 1)[0]
    return value


def configure_logging(level: str = "INFO") -> None:
    """JSON on stderr for the root logger, unless it has handlers already (uvicorn, pytest)."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler])
