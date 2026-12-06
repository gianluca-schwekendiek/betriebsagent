"""Pace of a benchmark run: the tested model stays below its token quota per minute."""

import pytest

from app.benchmark.runs import Pace

pytestmark = pytest.mark.anyio


class Clock:
    """A clock that only moves when the pace sleeps or the test moves it."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


async def test_a_case_waits_only_when_the_minute_has_no_room_for_it() -> None:
    clock = Clock()
    pace = Pace(66_000, 6_400, clock=clock, sleep=clock.sleep)
    await pace.wait()
    pace.add(30_000)
    clock.now += 10
    # 30.000 used, one more case of the average size fits.
    await pace.wait()
    pace.add(30_000)
    clock.now += 10
    # 60.000 used: wait until the first case is older than a minute.
    await pace.wait()
    assert clock.slept == [40.0]


async def test_a_case_above_the_budget_runs_once_the_window_is_empty() -> None:
    clock = Clock()
    # The estimate of the first case is above the budget; with an empty window it runs at once.
    pace = Pace(5_000, 6_400, clock=clock, sleep=clock.sleep)
    await pace.wait()
    pace.add(50_000)
    await pace.wait()
    assert clock.slept == [60.0]
