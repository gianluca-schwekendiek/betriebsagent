"""DBOS with PostgreSQL 18, SQLAlchemy 2.1 and psycopg 3.3 (decisions 0003 and 0004).

DBOS itself is not tested with this combination. Every phase runs in its own process, so the
crash is a real SIGKILL and recovery starts from the database only.
"""

import json
import os
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
import sqlalchemy
from sqlalchemy import Engine, create_engine, text

from app.core.db import owner_database_url
from app.core.settings import Settings
from app.workflows.dbos_engine import (
    EngineConfigurationError,
    dbos_config,
    migrate_system_database,
)

TEST_DATABASE = os.environ.get("WORKFLOW_DB_NAME_TEST", "business_agent_dbos_test")
PROCESS_TIMEOUT_SECONDS = 90
WORKFLOW_TABLES = ("workflow_status", "workflow_input", "workflow_output", "operation_outputs")


@pytest.fixture
def settings() -> Settings:
    assert TEST_DATABASE.endswith("_test")
    return Settings(app_env="test", workflow_db_name=TEST_DATABASE)


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    """Owner connection to the DBOS test database, starting without the DBOS schema."""
    engine = create_engine(owner_database_url(settings, database=settings.workflow_db_name))
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS dbos CASCADE"))
    yield engine
    engine.dispose()


def _command(phase: str, workflow_id: str, step_log: Path) -> list[str]:
    module = "tests.integration.dbos_probe"
    return [sys.executable, "-m", module, phase, workflow_id, str(step_log)]


def _environment() -> dict[str, str]:
    return {**os.environ, "APP_ENV": "test", "WORKFLOW_DB_NAME": TEST_DATABASE}


def _run(phase: str, workflow_id: str, step_log: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _command(phase, workflow_id, step_log),
        env=_environment(),
        capture_output=True,
        text=True,
        timeout=PROCESS_TIMEOUT_SECONDS,
        check=False,
    )


def _steps(step_log: Path) -> list[str]:
    return step_log.read_text(encoding="utf-8").split() if step_log.exists() else []


def _crash_in_second_step(workflow_id: str, step_log: Path, output: Path) -> None:
    with output.open("w", encoding="utf-8") as file:
        process = subprocess.Popen(
            _command("crash", workflow_id, step_log),
            env=_environment(),
            stdout=file,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + PROCESS_TIMEOUT_SECONDS
            while "second" not in _steps(step_log):
                assert process.poll() is None, output.read_text(encoding="utf-8")
                assert time.monotonic() < deadline, "the second step did not start"
                time.sleep(0.1)
        finally:
            process.kill()
            process.wait(timeout=PROCESS_TIMEOUT_SECONDS)


def _count(engine: Engine, table: str, workflow_id: str) -> int:
    with engine.connect() as connection:
        query = text(f"SELECT count(*) FROM dbos.{table} WHERE workflow_uuid = :id")  # noqa: S608
        return int(connection.execute(query, {"id": workflow_id}).scalar_one())


def test_versions_under_test(engine: Engine) -> None:
    with engine.connect() as connection:
        server = int(connection.execute(text("SHOW server_version_num")).scalar_one())
    assert server // 10_000 == 18
    assert sqlalchemy.__version__.startswith("2.1.")
    assert psycopg.__version__.startswith("3.3.")


def test_launch_fails_without_schema(engine: Engine, settings: Settings, tmp_path: Path) -> None:
    result = _run("recover", str(uuid.uuid4()), tmp_path / "steps.log")
    assert result.returncode != 0
    assert "run_migrations disabled" in result.stderr
    password = settings.read_secret("app_db_password").get_secret_value()
    assert password not in result.stdout + result.stderr
    with engine.connect() as connection:
        query = text("SELECT count(*) FROM pg_namespace WHERE nspname = 'dbos'")
        assert connection.execute(query).scalar_one() == 0


def test_recovery_after_sigkill_and_deletion(
    engine: Engine, settings: Settings, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    workflow_id = f"probe-{uuid.uuid4()}"
    step_log, crash_output = tmp_path / "steps.log", tmp_path / "crash.log"
    migrate_system_database(settings)
    migrate_system_database(settings)  # safe to repeat

    _crash_in_second_step(workflow_id, step_log, crash_output)
    assert _steps(step_log) == ["first", "second"]
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status, executor_id, application_version, serialization"
                " FROM dbos.workflow_status WHERE workflow_uuid = :id"
            ),
            {"id": workflow_id},
        ).one()
    assert tuple(row) == ("PENDING", "api", "1", "portable_json")

    # The finished first step is not repeated; the interrupted second step runs again.
    recovered = _run("recover", workflow_id, step_log)
    assert recovered.returncode == 0, recovered.stderr
    result = json.loads(recovered.stdout.splitlines()[-1])
    assert result == {"case_id": "case-1", "outcome": "ok", "second": "done"}
    assert _steps(step_log) == ["first", "second", "second"]

    with engine.connect() as connection:
        formats = connection.execute(
            text("SELECT serialization FROM dbos.operation_outputs WHERE workflow_uuid = :id"),
            {"id": workflow_id},
        ).scalars()
        assert set(formats) == {"portable_json"}

    deleted = _run("delete", workflow_id, step_log)
    assert deleted.returncode == 0, deleted.stderr
    assert json.loads(deleted.stdout.splitlines()[-1]) == {"gone": True}
    assert {table: _count(engine, table, workflow_id) for table in WORKFLOW_TABLES} == (
        dict.fromkeys(WORKFLOW_TABLES, 0)
    )

    password = settings.read_secret("app_db_password").get_secret_value()
    migration = capfd.readouterr()
    logs = [migration.out, migration.err, crash_output.read_text(encoding="utf-8")]
    logs += [recovered.stdout, recovered.stderr, deleted.stdout, deleted.stderr]
    assert not any(password in log for log in logs)


def test_environment_cannot_override_the_configuration(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert dbos_config(settings)["application_version"] == "1"
    monkeypatch.setenv("DBOS__APPVERSION", "other")
    with pytest.raises(EngineConfigurationError, match="DBOS__APPVERSION"):
        dbos_config(settings)
