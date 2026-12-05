"""Login limit per client address: free failures, doubling waits, forgetting, bounded memory."""

import pytest

from app.auth.throttle import LoginThrottle

ADDRESS = "203.0.113.7"


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _throttle(clock: Clock, max_addresses: int = 100) -> LoginThrottle:
    return LoginThrottle(
        free_failures=3,
        max_wait_seconds=60,
        forget_seconds=3_600,
        max_addresses=max_addresses,
        clock=clock,
    )


def _fail(throttle: LoginThrottle, times: int, address: str | None = ADDRESS) -> None:
    for _ in range(times):
        throttle.failed(address)


def test_the_free_failures_cost_no_wait(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 3)
    assert throttle.wait_seconds(ADDRESS) == 0


def test_each_further_failure_doubles_the_wait_up_to_the_limit(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 3)
    waits = []
    for _ in range(8):
        throttle.failed(ADDRESS)
        waits.append(throttle.wait_seconds(ADDRESS))
    assert waits == [1, 2, 4, 8, 16, 32, 60, 60]


def test_the_wait_runs_out(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 5)
    assert throttle.wait_seconds(ADDRESS) == 2
    clock.now += 1.5
    assert throttle.wait_seconds(ADDRESS) == 1
    clock.now += 0.5
    assert throttle.wait_seconds(ADDRESS) == 0


def test_an_address_without_new_failures_is_forgotten(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 3)
    clock.now += 3_600
    throttle.failed(ADDRESS)
    assert throttle.wait_seconds(ADDRESS) == 0


def test_a_complete_login_resets_the_address(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 3)
    throttle.succeeded(ADDRESS)
    throttle.failed(ADDRESS)
    assert throttle.wait_seconds(ADDRESS) == 0


def test_addresses_count_separately(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 4)
    assert throttle.wait_seconds(ADDRESS) == 1
    assert throttle.wait_seconds("203.0.113.8") == 0


def test_ipv6_counts_per_64_and_mapped_ipv4_as_ipv4(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 2, "2001:db8:1:2::a")
    _fail(throttle, 2, "2001:db8:1:2:ffff::b")
    assert throttle.wait_seconds("2001:db8:1:2::c") == 1
    assert throttle.wait_seconds("2001:db8:1:3::a") == 0

    _fail(throttle, 4, f"::ffff:{ADDRESS}")
    assert throttle.wait_seconds(ADDRESS) == 1


def test_without_an_address_all_such_requests_share_one_count(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 2, "")
    _fail(throttle, 2, None)
    assert throttle.wait_seconds(None) == 1


def test_memory_stays_bounded_and_drops_the_oldest(clock: Clock) -> None:
    throttle = _throttle(clock, max_addresses=2)
    _fail(throttle, 4, "198.51.100.1")
    _fail(throttle, 4, "198.51.100.2")
    _fail(throttle, 4, "198.51.100.3")
    assert throttle.wait_seconds("198.51.100.1") == 0
    assert throttle.wait_seconds("198.51.100.3") == 1


def test_many_failures_do_not_overflow(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 5_000)
    assert throttle.wait_seconds(ADDRESS) == 60


def test_at_most_two_checks_run_at_once_per_address(clock: Clock) -> None:
    """Review M9: a burst must not pass the check before its failures count."""
    throttle = _throttle(clock)
    with (
        throttle.attempt(ADDRESS) as first,
        throttle.attempt(ADDRESS) as second,
        throttle.attempt(ADDRESS) as third,
        throttle.attempt("203.0.113.8") as other,
    ):
        assert (first, second, third, other) == (0, 0, 1, 0)
    with throttle.attempt(ADDRESS) as again:
        assert again == 0


def test_a_waiting_address_starts_no_check(clock: Clock) -> None:
    throttle = _throttle(clock)
    _fail(throttle, 4)
    with throttle.attempt(ADDRESS) as wait:
        assert wait == 1
    clock.now += 1
    with throttle.attempt(ADDRESS) as wait:
        assert wait == 0
