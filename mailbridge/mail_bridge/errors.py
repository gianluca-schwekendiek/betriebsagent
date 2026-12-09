"""Errors the adapter answers with: a status and a fixed code, never the server's text, which can
contain the user name."""

from typing import Final

INVALID: Final = 400
AUTH: Final = 401
NOT_FOUND: Final = 404
UPSTREAM: Final = 502


class BridgeError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
