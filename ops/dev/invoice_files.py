"""Writes the fictitious test invoices to data/invoices (test data only).

Usage: docker compose run --rm dev invoice-files. The output is committed; the files come from
backend/tests/invoice_samples.py, which the tests also use.
"""

from pathlib import Path
from typing import Final

from tests.invoice_samples import SAMPLES

ROOT: Final = Path(__file__).resolve().parents[2] / "data" / "invoices"


def main() -> None:
    ROOT.mkdir(exist_ok=True)
    for name, content in SAMPLES.items():
        (ROOT / name).write_bytes(content)


if __name__ == "__main__":
    main()
