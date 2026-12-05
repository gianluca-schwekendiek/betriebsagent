"""Download aws_signing_helper for one architecture and check it (build stage of the API image).

Version and SHA-256 from the AWS documentation of IAM Roles Anywhere, read on 04.12.2026:
https://docs.aws.amazon.com/rolesanywhere/latest/userguide/credential-helper.html
AWS signs only the Darwin and Windows releases; for Linux, the checksum is the only check.

Usage: python fetch_signing_helper.py <amd64|arm64> <target file>
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

VERSION = "1.8.6"
RELEASES = {
    "amd64": ("X86_64", "3553fdc515e5682541a9ebdd37031ec7f461169aa13ccbb6fbd5b7259644113d"),
    "arm64": ("Aarch64", "b8a1800a9f483674a376170e1eabc0796a4ad3b7ac048670de9346975e9925dc"),
}
URL = "https://rolesanywhere.amazonaws.com/releases/{version}/{arch}/Linux/Amzn2023/aws_signing_helper"


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in RELEASES:  # noqa: PLR2004
        sys.stderr.write(f"usage: {argv[0]} <{'|'.join(RELEASES)}> <target file>\n")
        return 2
    arch, expected = RELEASES[argv[1]]
    url = URL.format(version=VERSION, arch=arch)
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 (fixed https URL)
        data = response.read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        sys.stderr.write(f"checksum mismatch for {url}: {actual}\n")
        return 1
    target = Path(argv[2])
    target.write_bytes(data)
    target.chmod(0o755)
    sys.stdout.write(f"aws_signing_helper {VERSION} ({arch}) checked\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
