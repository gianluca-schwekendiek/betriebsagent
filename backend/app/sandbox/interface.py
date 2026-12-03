"""Public interface of the sandbox module (decision 0036).

Files of unknown origin are read only by the separate runner: under gVisor, without network and
without secrets, one job per fresh sandbox. This module only hands files over and validates the
results; it never parses such files itself.
"""

from typing import Protocol

from app.core.settings import Settings
from app.sandbox.types import (
    InvoiceFields,
    LineFields,
    RejectedResult,
    SandboxError,
    SandboxResult,
    SellerFields,
    StructuredResult,
    TextResult,
)
from app.sandbox.volume import VolumeSandbox


class SandboxRunner(Protocol):
    async def read_invoice(self, content: bytes) -> SandboxResult:
        """Structured fields, the text of a PDF without XML, or a rejection with a reason code.
        Raises SandboxError if the runner gives no valid result in time."""
        ...


def create_sandbox(settings: Settings) -> SandboxRunner:
    return VolumeSandbox(settings.sandbox_jobs_dir, settings.sandbox_timeout_seconds)


__all__ = [
    "InvoiceFields",
    "LineFields",
    "RejectedResult",
    "SandboxError",
    "SandboxResult",
    "SandboxRunner",
    "SellerFields",
    "StructuredResult",
    "TextResult",
    "create_sandbox",
]
