"""The real DBOS engine in this process: start, stop, restart and other versions."""

import asyncio
import os
from collections.abc import Iterator

import pytest
from dbos._sys_db import SystemDatabase
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from app.core.db import owner_database_url
from app.core.settings import Settings
from app.workflows import dbos_engine
from app.workflows.dbos_engine import DbosEngine, migrate_system_database
from app.workflows.interface import ProcessDefinition, RunStep
from tests.integration.helpers import wait_until

pytestmark = pytest.mark.anyio

TEST_DATABASE = os.environ.get("WORKFLOW_DB_NAME_TEST", "business_agent_dbos_test")


@pytest.fixture
def dbos_settings() -> Settings:
    assert TEST_DATABASE.endswith("_test")
    return Settings(app_env="test", workflow_db_name=TEST_DATABASE)


@pytest.fixture
def workflow_db(dbos_settings: Settings) -> Iterator[Engine]:
    """The DBOS test database with a new, empty schema; the owner's connection, while the
    engine runs as app."""
    owner = owner_database_url(dbos_settings, database=dbos_settings.workflow_db_name)
    engine = create_engine(owner)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS dbos CASCADE"))
    migrate_system_database(dbos_settings)
    yield engine
    engine.dispose()


class Recorder:
    """A process with two steps; the second one can be held."""

    def __init__(self) -> None:
        self.steps: list[str] = []
        self.was_cancelled = False
        self.release = asyncio.Event()
        self.second_started = asyncio.Event()

    async def run(self, run_step: RunStep, argument: str) -> str:
        async def first() -> str:
            self.steps.append(f"first:{argument}")
            return "ok"

        async def second() -> str:
            self.steps.append(f"second:{argument}")
            self.second_started.set()
            try:
                await self.release.wait()
            except asyncio.CancelledError:
                self.was_cancelled = True
                raise
            return "done"

        assert await run_step("first", first) == "ok"
        return await run_step("second", second)

    @property
    def definition(self) -> ProcessDefinition:
        return ProcessDefinition(name="test_process", run=self.run, max_recoveries=3)


async def _until(engine: DbosEngine, workflow_id: str, state: str) -> None:
    async def reached() -> bool:
        return await engine.state(workflow_id) == state

    await wait_until(reached)


async def test_restart_continues_after_the_last_finished_step(
    workflow_db: Engine, dbos_settings: Settings
) -> None:
    before = Recorder()
    engine = DbosEngine(dbos_settings)
    await engine.launch([before.definition])
    assert await engine.state("id-1") is None
    await engine.start("test_process", "id-1", "a")
    await before.second_started.wait()
    assert await engine.state("id-1") == "running"
    await engine.shutdown()
    # The thread pool works again; password checks need it.
    assert await asyncio.to_thread(lambda: 42) == 42

    after = Recorder()
    after.release.set()
    engine = DbosEngine(dbos_settings)
    await engine.launch([after.definition])
    try:
        await _until(engine, "id-1", "finished")
        # The same ID never runs again.
        await engine.start("test_process", "id-1", "a")
        await asyncio.sleep(0.2)
        assert before.steps == ["first:a", "second:a"]
        assert after.steps == ["second:a"]

        with workflow_db.connect() as connection:
            query = text("SELECT serialization FROM dbos.operation_outputs")
            assert set(connection.execute(query).scalars()) == {"portable_json"}
        await engine.delete("id-1")
        await engine.delete("id-1")
        assert await engine.state("id-1") is None
    finally:
        await engine.shutdown()
    assert await asyncio.to_thread(lambda: 42) == 42


async def test_deleting_a_running_workflow_ends_it_first(
    workflow_db: Engine, dbos_settings: Settings
) -> None:
    recorder = Recorder()
    engine = DbosEngine(dbos_settings)
    await engine.launch([recorder.definition])
    try:
        await engine.start("test_process", "id-1", "a")
        await recorder.second_started.wait()
        await engine.delete("id-1")
        assert recorder.was_cancelled
        recorder.release.set()
        # Enough time for a workflow that still runs to store something.
        await asyncio.sleep(0.5)
        assert await engine.state("id-1") is None
        with workflow_db.connect() as connection:
            for table in ("workflow_status", "operation_outputs"):
                query = text(f"SELECT count(*) FROM dbos.{table}")  # noqa: S608
                assert connection.execute(query).scalar_one() == 0, table
    finally:
        await engine.shutdown()


async def test_a_failure_that_could_not_be_stored_is_failed(
    workflow_db: Engine, dbos_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise, the workflow would look active until the next start of the API."""

    def unavailable(*_args: object, **_options: object) -> bool:
        raise OperationalError("statement", {}, Exception("unknown host"))

    async def fail(run_step: RunStep, _argument: str) -> str:
        async def step() -> str:
            raise RuntimeError("step")

        return await run_step("step", step)

    engine = DbosEngine(dbos_settings)
    failing = ProcessDefinition(name="failing", run=fail, max_recoveries=3)
    await engine.launch([failing])
    try:
        with monkeypatch.context() as patch:
            for method in ("record_operation_result", "update_workflow_outcome"):
                patch.setattr(SystemDatabase, method, unavailable)
            await engine.start("failing", "id-1", "a")
            await _until(engine, "id-1", "failed")
        with workflow_db.connect() as connection:
            query = text("SELECT status FROM dbos.workflow_status")
            assert connection.execute(query).scalar_one() == "PENDING"
        assert await engine.state("id-1") == "failed"
        await engine.delete("id-1")
        assert await engine.state("id-1") is None
    finally:
        await engine.shutdown()


@pytest.mark.usefixtures("workflow_db")
async def test_failed_and_outdated_workflows_are_failed(
    dbos_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(run_step: RunStep, _argument: str) -> str:
        async def step() -> str:
            raise RuntimeError("step")

        return await run_step("step", step)

    recorder = Recorder()
    engine = DbosEngine(dbos_settings)
    failing = ProcessDefinition(name="failing", run=fail, max_recoveries=3)
    await engine.launch([recorder.definition, failing])
    await engine.start("failing", "failed-1", "a")
    await _until(engine, "failed-1", "failed")
    await engine.start("test_process", "old-1", "a")
    await recorder.second_started.wait()
    await engine.shutdown()

    monkeypatch.setattr(dbos_engine, "APPLICATION_VERSION", "2")
    newer = Recorder()
    newer.release.set()
    engine = DbosEngine(dbos_settings)
    await engine.launch([newer.definition, failing])
    try:
        await asyncio.sleep(1)
        assert await engine.state("old-1") == "failed"
        assert newer.steps == []
        assert await engine.state("failed-1") == "failed"
    finally:
        await engine.shutdown()


async def test_failed_launch_can_be_repeated(workflow_db: Engine, dbos_settings: Settings) -> None:
    with workflow_db.begin() as connection:
        connection.execute(text("DROP SCHEMA dbos CASCADE"))
    recorder = Recorder()
    recorder.release.set()
    engine = DbosEngine(dbos_settings)
    with pytest.raises(Exception, match="run_migrations disabled"):
        await engine.launch([recorder.definition])
    migrate_system_database(dbos_settings)
    await engine.launch([recorder.definition])
    try:
        await engine.start("test_process", "id-1", "a")
        await _until(engine, "id-1", "finished")
    finally:
        await engine.shutdown()
