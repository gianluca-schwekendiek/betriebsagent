"""Login limit per client address (milestone 9): growing waits after repeated failures.

The lock per account (decision 0009) stops guessing on one account, but anyone can trigger it on
purpose. This limit slows down guessing from one address across all accounts, and an address that
has to wait cannot count towards an account's lock either. It lives in memory only: no address is
stored, and a restart of api forgets it. A complete login resets the address, so people behind one
address are not held up by their own typing errors. IPv6 addresses count per /64, which one
connection usually gets whole.
"""

import ipaddress
import math
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

# 2**30 seconds is far above any wait; the exponent stops there.
_MAX_EXPONENT = 30


@dataclass(slots=True)
class _Failures:
    count: int
    last: float
    blocked_until: float


class LoginThrottle:
    """Counts failed passwords and codes per address; beyond the free ones, waits double."""

    def __init__(
        self,
        free_failures: int,
        max_wait_seconds: float,
        forget_seconds: float,
        max_addresses: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._free = free_failures
        self._max_wait = max_wait_seconds
        self._forget = forget_seconds
        self._max_addresses = max_addresses
        self._clock = clock
        self._entries: OrderedDict[str, _Failures] = OrderedDict()

    def wait_seconds(self, address: str | None) -> int:
        """Whole seconds until the address may try again; 0 means now."""
        entry = self._current(_key(address))
        if entry is None:
            return 0
        return max(0, math.ceil(entry.blocked_until - self._clock()))

    def failed(self, address: str | None) -> None:
        """One more failure; from the first beyond the free ones: 1 s, 2 s, 4 s and so on."""
        key, now = _key(address), self._clock()
        entry = self._current(key) or _Failures(count=0, last=now, blocked_until=now)
        entry.count += 1
        entry.last = now
        beyond = entry.count - self._free
        if beyond > 0:
            wait = min(self._max_wait, 2.0 ** min(beyond - 1, _MAX_EXPONENT))
            entry.blocked_until = now + wait
        self._entries[key] = entry
        self._entries.move_to_end(key)
        # A flood of addresses pushes out the oldest, so memory stays bounded.
        while len(self._entries) > self._max_addresses:
            self._entries.popitem(last=False)

    def succeeded(self, address: str | None) -> None:
        """A complete login: the address starts again."""
        self._entries.pop(_key(address), None)

    def _current(self, key: str) -> _Failures | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if self._clock() >= max(entry.last + self._forget, entry.blocked_until):
            del self._entries[key]
            return None
        return entry


def _key(address: str | None) -> str:
    if not address:
        return "-"
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.IPv6Network((ip, 64), strict=False))
    return str(ip)
