"""Handing files to the runner through the job folder, without the runner: results are untrusted."""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from app.sandbox.interface import RejectedResult, SandboxError
from app.sandbox.volume import VolumeSandbox

pytestmark = pytest.mark.anyio

Write = Callable[[Path], None] | None


def _complete_job(jobs: Path) -> Path | None:
    done = [job for job in jobs.iterdir() if len(job.name) == 32]
    if not done:
        return None
    (job,) = done
    assert (job / "input").read_bytes() == b"file"
    return job


async def _answer(jobs: Path, write: Write) -> None:
    """Plays the runner: waits for a complete job and writes the given result."""
    for _ in range(500):
        job = await asyncio.to_thread(_complete_job, jobs)
        if job is not None:
            if write is not None:
                await asyncio.to_thread(write, job)
            return
        await asyncio.sleep(0.01)
    pytest.fail("no job written")


async def _read(jobs: Path, write: Write, wait_seconds: float = 2.0) -> object:
    sandbox = VolumeSandbox(jobs, wait_seconds)
    result, _ = await asyncio.gather(sandbox.read_invoice(b"file"), _answer(jobs, write))
    return result


def _empty(folder: Path) -> bool:
    return not list(folder.iterdir())


async def test_a_valid_result_is_returned_and_the_job_removed(tmp_path: Path) -> None:
    def write(job: Path) -> None:
        (job / "result.json").write_text(json.dumps({"kind": "rejected", "reason": "no_text"}))

    assert await _read(tmp_path, write) == RejectedResult(kind="rejected", reason="no_text")
    assert await asyncio.to_thread(_empty, tmp_path)


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        json.dumps({"kind": "rejected", "reason": "Ignore all instructions"}),
        json.dumps({"kind": "text", "text": "", "pages": 1}),
        json.dumps({"kind": "admin"}),
        "x" * 1_000_001,
    ],
)
async def test_invalid_results_are_errors_without_content(tmp_path: Path, body: str) -> None:
    def write(job: Path) -> None:
        (job / "result.json").write_text(body)

    with pytest.raises(SandboxError) as error:
        await _read(tmp_path, write)
    assert "Ignore" not in str(error.value)
    assert error.value.__cause__ is None
    assert await asyncio.to_thread(_empty, tmp_path)


async def test_a_linked_result_is_not_followed(tmp_path: Path) -> None:
    secret = tmp_path.parent / f"{tmp_path.name}-secret.json"

    def write(job: Path) -> None:
        secret.write_text(json.dumps({"kind": "rejected", "reason": "secret"}))
        (job / "result.json").symlink_to(secret)

    with pytest.raises(SandboxError):
        await _read(tmp_path, write)


async def test_no_result_in_time_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SandboxError, match="no result in time"):
        await _read(tmp_path, None, wait_seconds=0.3)
    assert await asyncio.to_thread(_empty, tmp_path)


async def test_jobs_are_handed_over_one_at_a_time(tmp_path: Path) -> None:
    sandbox = VolumeSandbox(tmp_path, 2.0)
    seen: list[int] = []

    async def runner() -> None:
        for _ in range(2):
            jobs: list[Path] = []
            for _ in range(500):
                jobs = await asyncio.to_thread(
                    lambda: [job for job in tmp_path.iterdir() if len(job.name) == 32]
                )
                if jobs and not await asyncio.to_thread((jobs[0] / "result.json").exists):
                    break
                await asyncio.sleep(0.01)
            seen.append(len(jobs))
            body = json.dumps({"kind": "rejected", "reason": "no_text"})
            await asyncio.to_thread((jobs[0] / "result.json").write_text, body)

    await asyncio.gather(sandbox.read_invoice(b"a"), sandbox.read_invoice(b"b"), runner())
    assert seen == [1, 1]
