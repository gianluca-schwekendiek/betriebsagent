"""Separate process for test_dbos_compat.py.

Usage: python -m tests.integration.dbos_probe <phase> <workflow id> <step log>

- crash: start the workflow and block in its second step until the test kills the process
- recover: launch again, wait for the result and print it
- delete: delete the workflow and print whether it is gone
"""

import asyncio
import json
import sys
from pathlib import Path

from dbos import DBOS, SetWorkflowID, WorkflowHandleAsync

from app.core.settings import Settings
from app.workflows.dbos_engine import dbos_config

PHASE, WORKFLOW_ID, STEP_LOG = sys.argv[1], sys.argv[2], Path(sys.argv[3])
BLOCK_SECONDS = 600
RESULT_TIMEOUT_SECONDS = 30


def _record(step: str) -> None:
    with STEP_LOG.open("a", encoding="utf-8") as file:
        file.write(step + "\n")


@DBOS.step(name="probe.first", retries_allowed=False)
async def first(case_id: str) -> dict[str, str]:
    _record("first")
    return {"case_id": case_id, "outcome": "ok"}


@DBOS.step(name="probe.second", retries_allowed=False)
async def second() -> str:
    _record("second")
    if PHASE == "crash":
        await asyncio.sleep(BLOCK_SECONDS)
    return "done"


@DBOS.workflow(name="probe.workflow", max_recovery_attempts=3)
async def probe(case_id: str) -> dict[str, str]:
    result = await first(case_id)
    return {**result, "second": await second()}


async def _run() -> object:
    if PHASE == "crash":
        with SetWorkflowID(WORKFLOW_ID):
            await DBOS.start_workflow_async(probe, "case-1")
        await asyncio.sleep(BLOCK_SECONDS)
        return None
    if PHASE == "recover":
        handle: WorkflowHandleAsync[dict[str, str]] = await DBOS.retrieve_workflow_async(
            WORKFLOW_ID
        )
        return await asyncio.wait_for(handle.get_result(), RESULT_TIMEOUT_SECONDS)
    await DBOS.delete_workflow_async(WORKFLOW_ID)
    return {"gone": await DBOS.get_workflow_status_async(WORKFLOW_ID) is None}


async def main() -> None:
    DBOS(config=dbos_config(Settings()))
    try:
        DBOS.launch()
        output = await _run()
    finally:
        DBOS.destroy()
    sys.stdout.write(json.dumps(output) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
