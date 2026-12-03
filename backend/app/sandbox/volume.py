"""The sandbox runner is reached only through a shared folder: it has no network (decision 0036).

A job is written under a temporary name and renamed, so the runner only sees complete jobs. The
result comes from a process that read untrusted input: it is read without following links, with
a size limit, and validated strictly. The job folder is removed afterwards.
"""

import asyncio
import json
import os
import shutil
import stat
import time
import uuid
from pathlib import Path
from typing import Final

from pydantic import TypeAdapter, ValidationError

from app.sandbox.types import SandboxError, SandboxResult

MAX_RESULT_BYTES: Final = 1_000_000
POLL_SECONDS: Final = 0.2
# Leftovers of jobs whose caller crashed are removed after this time.
STALE_SECONDS: Final = 3_600
_RESULT: Final = TypeAdapter[SandboxResult](SandboxResult)


def _read_result(job: Path) -> bytes | None:
    """The result file's content; None while it does not exist yet."""
    try:
        if not stat.S_ISDIR(job.lstat().st_mode):
            raise SandboxError("job folder replaced")
        fd = os.open(job / "result.json", os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SandboxError(f"result not readable ({type(exc).__name__})") from None
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise SandboxError("result is not a regular file")
        data = handle.read(MAX_RESULT_BYTES + 1)
    if len(data) > MAX_RESULT_BYTES:
        raise SandboxError("result too large")
    return data


def _remove_stale(jobs: Path) -> None:
    now = time.time()
    for entry in jobs.iterdir():
        try:
            if now - entry.lstat().st_mtime > STALE_SECONDS:
                if entry.is_symlink() or not entry.is_dir():
                    entry.unlink()
                else:
                    shutil.rmtree(entry)
        except OSError:
            continue


class VolumeSandbox:
    def __init__(self, jobs: Path, timeout_seconds: float) -> None:
        self._jobs = jobs
        self._timeout = timeout_seconds
        # One job at a time: the runner never sees another job it could tamper with, and the
        # time limit counts only while this job is in the folder.
        self._one_at_a_time = asyncio.Lock()

    def _submit(self, content: bytes) -> Path:
        """The runner shares the folder and its user ID, so nothing here follows a link."""
        _remove_stale(self._jobs)
        name = uuid.uuid4().hex
        temporary = self._jobs / f".{name}.tmp"
        temporary.mkdir(mode=0o700)
        folder = os.open(temporary, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            fd = os.open("input", flags, 0o600, dir_fd=folder)
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
        finally:
            os.close(folder)
        job = self._jobs / name
        temporary.rename(job)
        return job

    async def read_invoice(self, content: bytes) -> SandboxResult:
        """Read an invoice file in the sandbox. Raises SandboxError without a valid result."""
        async with self._one_at_a_time:
            return await self._read(content)

    async def _read(self, content: bytes) -> SandboxResult:
        job = await asyncio.to_thread(self._submit, content)
        try:
            deadline = time.monotonic() + self._timeout
            while (data := await asyncio.to_thread(_read_result, job)) is None:
                if time.monotonic() > deadline:
                    raise SandboxError("no result in time")
                await asyncio.sleep(POLL_SECONDS)
            try:
                return _RESULT.validate_python(json.loads(data))
            except ValueError, ValidationError:
                # Errors would contain data from the runner, so they are not chained.
                raise SandboxError("invalid result") from None
        finally:
            await asyncio.to_thread(shutil.rmtree, job, True)
