"""Login limits in memory: per client address (milestone 9), and per account and address.

`AccountAddressLock` stops guessing on one account: after a few wrong passwords, the account is
closed for that address only, so nobody can lock out its owner from elsewhere on purpose. The
lock of the whole account (decision 0009) comes much later.

`LoginThrottle` slows down guessing from one address across all accounts, and an address that has
to wait cannot count towards an account's lock either. Both live in memory only: no address is
stored, and a restart of api forgets them. A complete login resets the address, so people behind
one address are not held up by their own typing errors. IPv6 addresses count per /64, which one
connection usually gets whole.
"""

import hashlib
import ipaddress
import math
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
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
        *,
        max_addresses: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
        max_in_flight: int = 2,
    ) -> None:
        self._free = free_failures
        self._max_wait = max_wait_seconds
        self._forget = forget_seconds
        self._max_addresses = max_addresses
        self._clock = clock
        self._max_in_flight = max_in_flight
        self._entries: OrderedDict[str, _Failures] = OrderedDict()
        self._in_flight: dict[str, int] = {}

    @contextmanager
    def attempt(self, address: str | None) -> Iterator[int]:
        """One check of a password or code: yields the seconds to wait, 0 means go ahead.

        At most max_in_flight checks run at once per address. Otherwise, a burst of parallel
        requests would pass this point before the first of their failures counts (review M9).
        """
        key = _key(address)
        wait = self.wait_seconds(address)
        if wait == 0 and self._in_flight.get(key, 0) >= self._max_in_flight:
            wait = 1
        if wait > 0:
            yield wait
            return
        self._in_flight[key] = self._in_flight.get(key, 0) + 1
        try:
            yield 0
        finally:
            left = self._in_flight[key] - 1
            if left:
                self._in_flight[key] = left
            else:
                del self._in_flight[key]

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


class AccountAddressLock:
    """Closes one account for one address after too many wrong passwords (decision 0044).

    Unknown accounts count the same way, so the lock does not tell which ones exist. Accounts are
    kept as a hash, and like the addresses only in memory.
    """

    def __init__(
        self,
        max_failures: int,
        lock_seconds: float,
        forget_seconds: float,
        *,
        max_entries: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_failures = max_failures
        self._lock = lock_seconds
        self._forget = forget_seconds
        self._max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[tuple[str, str], _Failures] = OrderedDict()

    def is_locked(self, account: str, address: str | None) -> bool:
        entry = self._current(self._pair(account, address))
        return entry is not None and entry.blocked_until > self._clock()

    def failed(self, account: str, address: str | None) -> None:
        key, now = self._pair(account, address), self._clock()
        entry = self._current(key) or _Failures(count=0, last=now, blocked_until=now)
        entry.count += 1
        entry.last = now
        if entry.count >= self._max_failures:
            entry.count = 0
            entry.blocked_until = now + self._lock
        self._entries[key] = entry
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def succeeded(self, account: str, address: str | None) -> None:
        self._entries.pop(self._pair(account, address), None)

    def _current(self, key: tuple[str, str]) -> _Failures | None:
        entry = self._entries.get(key)
        if entry is not None and self._clock() >= max(
            entry.last + self._forget, entry.blocked_until
        ):
            del self._entries[key]
            return None
        return entry

    @staticmethod
    def _pair(account: str, address: str | None) -> tuple[str, str]:
        return hashlib.sha256(account.encode()).hexdigest(), _key(address)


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
