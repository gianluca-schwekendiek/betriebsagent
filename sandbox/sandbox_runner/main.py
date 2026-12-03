"""The runner: takes one job from the job folder, reads it in a limited child process, writes the
result and exits. Docker starts it again, so every job runs in a fresh sandbox (decision 0036).

Job folder (shared with `api` through a volume, no network):
    <jobs>/<32 hex digits>/input        the file, written by api
    <jobs>/<32 hex digits>/result.json  the result, written here (atomically, via a temporary name)
api creates a job under a temporary name and renames it, so a job folder is always complete.
"""

import contextlib
import json
import logging
import os
import re
import resource
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Final

log = logging.getLogger("sandbox_runner")

JOBS: Final = Path(os.environ.get("SANDBOX_JOBS_DIR", "/jobs"))
JOB_NAME: Final = re.compile(r"[0-9a-f]{32}")
MAX_INPUT_BYTES: Final = 5_000_000
MAX_RESULT_BYTES: Final = 1_000_000
TIMEOUT_SECONDS: Final = 30
POLL_SECONDS: Final = 0.2
# Limits of the child process (decision 0036): memory, CPU time, file size, open files.
LIMITS: Final = (
    (resource.RLIMIT_AS, 768 * 1024 * 1024),
    (resource.RLIMIT_CPU, 20),
    (resource.RLIMIT_FSIZE, 10 * 1024 * 1024),
    (resource.RLIMIT_NOFILE, 64),
)


def under_gvisor() -> bool:
    return "gvisor" in os.uname().release


def _limit() -> None:  # pragma: no cover - runs in the child before exec
    for kind, value in LIMITS:
        resource.setrlimit(kind, (value, value))


def _is_dir(path: Path) -> bool:
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except OSError:
        return False


def _read_regular(path: Path, limit: int) -> bytes | None:
    """The file's content, or None for a link, a non-regular file or too many bytes."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return None
        data = handle.read(limit + 1)
    return data if len(data) <= limit else None


def next_job(jobs: Path) -> Path | None:
    """The oldest complete job without a result."""
    candidates = []
    for entry in jobs.iterdir():
        complete = JOB_NAME.fullmatch(entry.name) and _is_dir(entry)
        if complete and not (entry / "result.json").exists():
            candidates.append((entry.lstat().st_mtime, entry.name, entry))
    return min(candidates)[2] if candidates else None


def run_parser(content: bytes, timeout: float = TIMEOUT_SECONDS) -> dict[str, object]:
    try:
        done = subprocess.run(
            [sys.executable, "-P", "-s", "-m", "sandbox_runner.parse"],
            input=content,
            capture_output=True,
            timeout=timeout,
            preexec_fn=_limit,
            env={"PATH": "/usr/bin:/bin", "PYTHONPATH": os.environ.get("PYTHONPATH", "")},
            cwd="/tmp",  # noqa: S108 - the child's scratch space, a tmpfs in the container
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"kind": "rejected", "reason": "timeout"}
    if done.returncode != 0 or len(done.stdout) > MAX_RESULT_BYTES:
        return {"kind": "rejected", "reason": "parser_failed"}
    try:
        result = json.loads(done.stdout)
    except ValueError:
        return {"kind": "rejected", "reason": "parser_failed"}
    if not isinstance(result, dict) or result.get("kind") not in {"structured", "text", "rejected"}:
        return {"kind": "rejected", "reason": "parser_failed"}
    return result


def _end_other_processes() -> None:
    """As PID 1 of the container: no process of the parse job survives it (a child that read a
    hostile file could otherwise wait for the next job). Docker restarts the container anyway."""
    if os.getpid() == 1:
        with contextlib.suppress(OSError):
            os.kill(-1, signal.SIGKILL)


def _write_result(job: Path, result: dict[str, object]) -> None:
    """Written without following a link the parse job may have left in its folder."""
    folder = os.open(job, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name in ("result.json.tmp", "result.json"):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(name, dir_fd=folder)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open("result.json.tmp", flags, 0o600, dir_fd=folder)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(json.dumps(result, ensure_ascii=True))
        os.rename("result.json.tmp", "result.json", src_dir_fd=folder, dst_dir_fd=folder)
    finally:
        os.close(folder)


def handle(job: Path) -> None:
    content = _read_regular(job / "input", MAX_INPUT_BYTES)
    result: dict[str, object] = (
        {"kind": "rejected", "reason": "too_large_or_missing"}
        if content is None
        else run_parser(content)
    )
    _end_other_processes()
    _write_result(job, result)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    sandbox = "gvisor" if under_gvisor() else "none"
    if os.environ.get("SANDBOX_REQUIRE_GVISOR") == "1" and sandbox != "gvisor":
        log.error("refusing to run: gVisor is required (SANDBOX_REQUIRE_GVISOR=1)")
        time.sleep(60)  # no fast restart loop
        return 3
    log.info("waiting for a job (sandbox=%s)", sandbox)
    while (job := next_job(JOBS)) is None:
        time.sleep(POLL_SECONDS)
    started = time.monotonic()
    handle(job)
    # Only the job ID and the duration, never content.
    log.info(
        "job %s done in %.2f s; exiting for a fresh sandbox", job.name, time.monotonic() - started
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
