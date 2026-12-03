"""Checks the isolation of the running runner from inside (decision 0036). Takes no input.

Usage: docker compose exec -T sandbox python -m sandbox_runner.selfcheck
Exit 0 only if every check passes; with SANDBOX_REQUIRE_GVISOR=1, gVisor is one of them. Prints
one line per check, without any content.
"""

import os
import socket
import sys
from pathlib import Path

from sandbox_runner.main import JOBS, under_gvisor

# Addresses that must not be reachable: the internet and a typical address of the compose network.
_TARGETS = (("1.1.1.1", 443), ("172.17.0.1", 80), ("172.18.0.1", 80))


def _no_network() -> bool:
    try:
        socket.getaddrinfo("example.com", 443)
    except OSError:
        pass
    else:
        return False
    for host, port in _TARGETS:
        try:
            with socket.create_connection((host, port), timeout=2):
                return False
        except OSError:
            continue
    return True


def _read_only_root() -> bool:
    try:
        Path("/selfcheck-probe").write_text("x", encoding="ascii")
    except OSError:
        return True
    return False


def _jobs_writable() -> bool:
    probe = JOBS / ".selfcheck"
    try:
        probe.write_text("x", encoding="ascii")
        probe.unlink()
    except OSError:
        return False
    return True


def _no_secrets() -> bool:
    return not any(
        Path(p).exists() for p in ("/run/secrets", "/run/bedrock-secrets", "/run/slack-secrets")
    )


def _not_root() -> bool:
    return os.getuid() != 0


def main() -> int:
    checks = {
        "no network": _no_network(),
        "read-only root": _read_only_root(),
        "job folder writable": _jobs_writable(),
        "no secrets mounted": _no_secrets(),
        "not root": _not_root(),
    }
    if os.environ.get("SANDBOX_REQUIRE_GVISOR") == "1":
        checks["gVisor"] = under_gvisor()
    for name, passed in checks.items():
        sys.stdout.write(f"{'ok' if passed else 'FAILED'}: {name}\n")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
