"""Benchmark runs for the dashboard (decision 0041), only for management.

Runs are started on the command line (`app.benchmark.cli run`); the API only reads them.
"""

import dataclasses
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.schemas import (
    BenchmarkResultResponse,
    BenchmarkRunDetailResponse,
    BenchmarkRunResponse,
)
from app.api.security import StateDep, require_roles
from app.auth.interface import ROLE_MANAGEMENT, UserInfo
from app.benchmark.interface import RunInfo

router = APIRouter(tags=["benchmark"])

Management = Annotated[UserInfo, Depends(require_roles(ROLE_MANAGEMENT))]


def _run(info: RunInfo) -> BenchmarkRunResponse:
    return BenchmarkRunResponse.model_validate(dataclasses.asdict(info))


@router.get("/runs")
async def list_runs(state: StateDep, _: Management) -> list[BenchmarkRunResponse]:
    return [_run(info) for info in await state.benchmark.list_runs()]


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, state: StateDep, _: Management) -> BenchmarkRunDetailResponse:
    detail = await state.benchmark.get(run_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lauf nicht gefunden.")
    return BenchmarkRunDetailResponse(
        **_run(detail.run).model_dump(),
        results=[
            BenchmarkResultResponse.model_validate(dataclasses.asdict(result))
            for result in detail.results
        ],
    )
