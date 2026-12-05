"""WorkflowEngine on DBOS. This is the only file in `app` that imports dbos."""

import asyncio
import os
from collections.abc import Callable, Coroutine, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Final

from dbos import DBOS, DBOSConfig, DBOSPortableJSONSerializer, SetWorkflowID
from sqlalchemy import NullPool, create_engine, text

from app.core.db import database_url, owner_database_url
from app.core.settings import Settings
from app.workflows.engine import ProcessDefinition, Step, WorkflowState

APP_NAME: Final = "business-agent"
EXECUTOR_ID: Final = "api"
# Increase for every incompatible change to a workflow. DBOS recovers unfinished workflows only
# with the version they started on.
APPLICATION_VERSION: Final = "1"

# These variables would override the configuration below or connect to DBOS services.
_FORBIDDEN_ENV_PREFIX: Final = "DBOS__"
_ACTIVE: Final = frozenset({"PENDING", "ENQUEUED", "DELAYED"})
# What DBOS 3.7.0 grants an application role on its default schema dbos (dbos/_migration.py,
# get_dbos_schema_permissions_sql); {role} is the quoted runtime role.
_RUNTIME_GRANTS: Final = (
    "GRANT USAGE ON SCHEMA dbos TO {role}",
    "GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA dbos TO {role}",
    "GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA dbos TO {role}",
    "GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA dbos TO {role}",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA dbos GRANT ALL ON TABLES TO {role}",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA dbos GRANT ALL ON SEQUENCES TO {role}",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA dbos GRANT EXECUTE ON FUNCTIONS TO {role}",
)


class EngineConfigurationError(RuntimeError):
    """The environment would change the engine configuration."""


def system_database_url(settings: Settings) -> str:
    """URL with password; never log it. DBOS would fall back to SQLite without a URL."""
    url = database_url(settings, database=settings.workflow_db_name)
    return url.render_as_string(hide_password=False)


def dbos_config(settings: Settings) -> DBOSConfig:
    forbidden = sorted(name for name in os.environ if name.startswith(_FORBIDDEN_ENV_PREFIX))
    if forbidden:
        raise EngineConfigurationError(", ".join(forbidden))
    return {
        "name": APP_NAME,
        "executor_id": EXECUTOR_ID,
        "application_version": APPLICATION_VERSION,
        "system_database_url": system_database_url(settings),
        "sys_db_pool_size": settings.workflow_db_pool_size,
        # JSON instead of pickle: only IDs and result codes are stored.
        "serializer": DBOSPortableJSONSerializer(),
        # Migrations run before the API starts; launch fails if the schema is missing or too old.
        "run_migrations": False,
        "enable_otlp": False,
        "log_level": "WARNING",
    }


def migrate_system_database(settings: Settings) -> None:
    """Create or update the DBOS schema as the owner of the database (milestone 9), then let the
    runtime role use it. DBOS manages the schema with its own migrations, not Alembic."""
    owner = owner_database_url(settings, database=settings.workflow_db_name)
    # Without application_role, which would make DBOS log the URL: the same grants follow here.
    DBOS.migrate(owner.render_as_string(hide_password=False))
    engine = create_engine(owner, poolclass=NullPool, hide_parameters=True)
    try:
        role = engine.dialect.identifier_preparer.quote(settings.db_user)
        with engine.begin() as connection:
            for grant in _RUNTIME_GRANTS:
                connection.execute(text(grant.format(role=role)))
    finally:
        engine.dispose()


async def _run_step(name: str, step: Step) -> str:
    async def call() -> str:
        return await step()

    # No automatic retries. After a crash, DBOS still repeats an interrupted step.
    return await DBOS.run_step_async({"name": name, "retries_allowed": False}, call)


class DbosEngine:
    """DBOS keeps its state globally: only one engine per process, and only in the API."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._workflows: dict[str, Callable[[str], Coroutine[Any, Any, str]]] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        # Workflows that failed in this process. If DBOS could not store that, for example during
        # a database outage, they still look active until the next launch.
        self._failed: set[str] = set()

    def _track(self, workflow_id: str, task: asyncio.Task[Any]) -> None:
        def forget(done: asyncio.Task[Any]) -> None:
            if self._tasks.get(workflow_id) is done:
                del self._tasks[workflow_id]
                if not done.cancelled() and done.exception() is not None:
                    self._failed.add(workflow_id)

        self._failed.discard(workflow_id)
        self._tasks[workflow_id] = task
        task.add_done_callback(forget)

    async def _cancel(self, tasks: Sequence[asyncio.Task[Any]]) -> None:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _register(self, process: ProcessDefinition) -> Callable[[str], Coroutine[Any, Any, str]]:
        async def workflow(argument: str) -> str:
            workflow_id, task = DBOS.workflow_id, asyncio.current_task()
            if workflow_id is not None and task is not None:
                self._track(workflow_id, task)
            return await process.run(_run_step, argument)

        decorator = DBOS.workflow(name=process.name, max_recovery_attempts=process.max_recoveries)
        return decorator(workflow)

    async def launch(self, processes: Sequence[ProcessDefinition]) -> None:
        config = dbos_config(self._settings)
        self._failed.clear()
        self._workflows = {process.name: self._register(process) for process in processes}
        try:
            DBOS(config=config)
            # Called on this event loop, so recovered workflows run here too.
            DBOS.launch()
        except BaseException:
            DBOS.destroy(destroy_registry=True)
            raise

    async def start(self, process: str, workflow_id: str, argument: str) -> None:
        with SetWorkflowID(workflow_id):
            await DBOS.start_workflow_async(self._workflows[process], argument)

    async def state(self, workflow_id: str) -> WorkflowState | None:
        # Before the query: DBOS stores the outcome before the task ends.
        has_failed = workflow_id in self._failed
        status = await DBOS.get_workflow_status_async(workflow_id)
        if status is None:
            return None
        if status.status == "SUCCESS":
            return "finished"
        is_current = status.app_version in {None, APPLICATION_VERSION}
        is_running = status.status in _ACTIVE and is_current and not has_failed
        return "running" if is_running else "failed"

    async def delete(self, workflow_id: str) -> None:
        # A running workflow would try to store results for the deleted data.
        task = self._tasks.get(workflow_id)
        if task is not None:
            await self._cancel([task])
        await DBOS.delete_workflow_async(workflow_id)
        self._failed.discard(workflow_id)

    async def shutdown(self) -> None:
        # DBOS does not stop workflows on this event loop. A cancelled step is not stored, so the
        # workflow stays pending and continues after the next launch.
        await self._cancel(list(self._tasks.values()))
        DBOS.destroy(destroy_registry=True)
        # DBOS replaced the thread pool of this event loop and has just closed it.
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor())
