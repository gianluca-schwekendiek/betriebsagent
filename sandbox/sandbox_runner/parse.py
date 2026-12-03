"""One parse job: the file on stdin, the JSON result on stdout.

The runner starts it as a child process with limits.
"""

import json
import sys
from typing import Final

from sandbox_runner.invoice import parse

MAX_INPUT_BYTES: Final = 5_000_000


def main() -> int:
    content = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
    if len(content) > MAX_INPUT_BYTES:
        result: dict[str, object] = {"kind": "rejected", "reason": "too_large"}
    else:
        result = parse(content)
    sys.stdout.write(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
