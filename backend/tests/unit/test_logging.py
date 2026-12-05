"""JSON logs (milestone 9): one object per line, no client address, no query string."""

import json
import logging
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app.core import logging as app_logging
from app.core.logging import JsonFormatter, configure_logging

LOG_CONFIG = Path(app_logging.__file__).with_name("logging.json")
ADDRESS = "203.0.113.7"
ACCESS_LINE = '%s - "%s %s HTTP/%s" %d'


def _record(name: str, msg: str, args: tuple[object, ...]) -> logging.LogRecord:
    return logging.LogRecord(name, logging.INFO, __file__, 1, msg, args, None)


def _formatted(record: logging.LogRecord) -> dict[str, str]:
    entry: dict[str, str] = json.loads(JsonFormatter().format(record))
    return entry


def test_a_record_is_one_json_object_with_time_level_logger_and_message() -> None:
    entry = _formatted(_record("app.workflows", "write failed error=%s", ("TimeoutError",)))

    assert entry["level"] == "INFO"
    assert entry["logger"] == "app.workflows"
    assert entry["message"] == "write failed error=TimeoutError"
    assert datetime.fromisoformat(entry["time"]).utcoffset() is not None
    assert "exception" not in entry


def test_the_traceback_is_part_of_the_object() -> None:
    try:
        raise TimeoutError("pipeline")
    except TimeoutError:
        record = logging.LogRecord(
            "app.x", logging.ERROR, __file__, 1, "failed", None, sys.exc_info()
        )

    entry = _formatted(record)

    assert entry["level"] == "ERROR"
    assert "TimeoutError: pipeline" in entry["exception"]


def test_the_access_line_has_neither_the_address_nor_the_query() -> None:
    args = (f"{ADDRESS}:51234", "GET", "/api/knowledge/search?q=Gehalt", "1.1", 200)

    entry = _formatted(_record("uvicorn.access", ACCESS_LINE, args))

    assert entry["message"] == '"GET /api/knowledge/search HTTP/1.1" 200'
    assert ADDRESS not in json.dumps(entry)
    assert "Gehalt" not in json.dumps(entry)


def test_the_websocket_line_has_no_address() -> None:
    args = (f"{ADDRESS}:4711", "/api/live")

    entry = _formatted(_record("uvicorn.error", '%s - "WebSocket %s" [accepted]', args))

    assert entry["message"] == '"WebSocket /api/live" [accepted]'


def test_a_line_with_unexpected_arguments_keeps_only_the_format() -> None:
    entry = _formatted(_record("uvicorn.access", ACCESS_LINE, (f"{ADDRESS}:1", "GET")))

    assert entry["message"] == '"%s %s HTTP/%s" %d'


def test_other_loggers_keep_their_arguments() -> None:
    entry = _formatted(_record("app.auth", '%s - "%s"', ("a", "b")))

    assert entry["message"] == 'a - "b"'


@contextmanager
def _bare_root() -> Iterator[logging.Logger]:
    """The root logger without pytest's handlers, which pytest adds only when the test runs."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers = []
    try:
        yield root
    finally:
        root.handlers = handlers
        root.setLevel(level)


def test_configure_logging_writes_json_on_a_bare_root() -> None:
    with _bare_root() as root:
        configure_logging()
        installed = root.handlers[:]

    assert len(installed) == 1
    assert isinstance(installed[0].formatter, JsonFormatter)


def test_configure_logging_keeps_handlers_that_exist() -> None:
    existing = logging.NullHandler()
    with _bare_root() as root:
        root.addHandler(existing)
        configure_logging()
        installed = root.handlers[:]

    assert installed == [existing]


def test_uvicorn_reads_the_log_config_and_writes_json() -> None:
    """The file the API image passes to uvicorn with --log-config, loaded the way uvicorn does."""
    script = "\n".join(
        [
            "import logging, sys, uvicorn",
            "uvicorn.Config('app.main:app', log_config=sys.argv[1])",
            "access = logging.getLogger('uvicorn.access')",
            f"access.info({ACCESS_LINE!r}, '{ADDRESS}:9', 'GET', '/api/x?q=1', '1.1', 200)",
            "logging.getLogger('uvicorn.error').info('Started server process [%d]', 7)",
            "logging.getLogger('app.test').warning('write failed error=%s', 'TimeoutError')",
        ]
    )

    result = subprocess.run(
        [sys.executable, "-c", script, str(LOG_CONFIG)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )

    entries = [json.loads(line) for line in result.stderr.splitlines()]
    assert [entry["message"] for entry in entries] == [
        '"GET /api/x HTTP/1.1" 200',
        "Started server process [7]",
        "write failed error=TimeoutError",
    ]
    assert ADDRESS not in result.stderr
    assert result.stdout == ""
