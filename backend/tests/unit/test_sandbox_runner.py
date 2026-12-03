"""The runner loop without Docker: picking jobs, limits of the child process, results."""

import json
import os
import resource
import time
from pathlib import Path

import pytest

from sandbox_runner import main as runner
from tests import invoice_samples as samples

JOB = "0123456789abcdef0123456789abcdef"


def _job(jobs: Path, name: str = JOB, content: bytes = b"<x/>") -> Path:
    job = jobs / name
    job.mkdir()
    (job / "input").write_bytes(content)
    return job


def test_next_job_takes_the_oldest_complete_job(tmp_path: Path) -> None:
    older = _job(tmp_path, "a" * 32)
    newer = _job(tmp_path, "b" * 32)
    os.utime(older, (time.time() - 10, time.time() - 10))
    _job(tmp_path, ".cccccccccccccccccccccccccccccccc.tmp")
    (tmp_path / ("d" * 32)).symlink_to(newer)
    assert runner.next_job(tmp_path) == older
    (older / "result.json").write_text("{}")
    assert runner.next_job(tmp_path) == newer


def test_handle_writes_the_parser_result(tmp_path: Path) -> None:
    job = _job(tmp_path, content=samples.ubl(samples.PO_4007))
    runner.handle(job)
    result = json.loads((job / "result.json").read_text())
    assert (result["kind"], result["invoice"]["number"]) == ("structured", "RE-2003-1120")
    assert not (job / "result.json.tmp").exists()


def test_a_linked_input_is_not_read(tmp_path: Path) -> None:
    secret = tmp_path / "secret"
    secret.write_text("geheim")
    job = tmp_path / JOB
    job.mkdir()
    (job / "input").symlink_to(secret)
    runner.handle(job)
    result = json.loads((job / "result.json").read_text())
    assert result == {"kind": "rejected", "reason": "too_large_or_missing"}


def test_too_large_input_is_not_read(tmp_path: Path) -> None:
    job = _job(tmp_path, content=b"<" + b"x" * runner.MAX_INPUT_BYTES)
    runner.handle(job)
    result = json.loads((job / "result.json").read_text())
    assert result == {"kind": "rejected", "reason": "too_large_or_missing"}


def test_the_child_runs_with_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """A parser that tries to allocate too much memory fails inside its limits."""
    monkeypatch.setattr(runner, "LIMITS", ((resource.RLIMIT_AS, 256 * 1024 * 1024),))
    result = runner.run_parser(samples.flate_bomb_pdf(300 << 20))
    assert result["kind"] == "rejected"


def test_a_hanging_parser_times_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = tmp_path / "sandbox_runner"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "parse.py").write_text("import time\ntime.sleep(30)\n")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    assert runner.run_parser(b"x", timeout=1) == {"kind": "rejected", "reason": "timeout"}


def test_unexpected_parser_output_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "sandbox_runner"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "parse.py").write_text('print(\'{"kind": "admin"}\')\n')
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    assert runner.run_parser(b"x") == {"kind": "rejected", "reason": "parser_failed"}


def test_gvisor_is_required_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANDBOX_REQUIRE_GVISOR", "1")
    monkeypatch.setattr(runner, "under_gvisor", lambda: False)
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    assert runner.main() == 3


def test_a_link_left_in_the_job_folder_is_not_followed(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere"
    target.write_text("unchanged")
    job = _job(tmp_path)
    (job / "result.json.tmp").symlink_to(target)
    (job / "result.json").symlink_to(target)
    runner.handle(job)
    assert target.read_text() == "unchanged"
    assert not (job / "result.json").is_symlink()
    assert json.loads((job / "result.json").read_text())["kind"] == "rejected"
