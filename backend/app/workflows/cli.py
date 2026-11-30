"""Workflow administration: `python -m app.workflows.cli migrate`.

Never launches DBOS: only the API process runs workflows.
"""

import argparse
import sys
from collections.abc import Sequence

from app.core.settings import get_settings
from app.workflows.dbos_engine import migrate_system_database


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.workflows.cli")
    parser.add_argument("command", choices=["migrate"])
    parser.parse_args(argv)
    migrate_system_database(get_settings())
    sys.stdout.write("workflow database is up to date\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
