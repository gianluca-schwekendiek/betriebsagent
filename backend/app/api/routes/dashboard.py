"""Dashboard (decision 0040): overview, knowledge sources and pipelines.

Only counts, times and codes, never content. The overview counts only the areas of the user;
knowledge sources and pipelines concern all areas and are for management only.
"""

from typing import Annotated, Final, Literal, cast

from fastapi import APIRouter, Depends

from app.agent.interface import day_estimate
from app.api.costs import day_costs
from app.api.schemas import (
    CaseCountResponse,
    DayCostResponse,
    OverviewResponse,
    PipelineResponse,
    ProblemResponse,
    SourceStatusResponse,
)
from app.api.security import CurrentUser, StateDep, require_roles, to_decider
from app.api.state import AppState
from app.auth.interface import ROLE_MANAGEMENT, UserInfo

router = APIRouter(tags=["dashboard"])

PROBLEM_HOURS: Final = 24
Management = Annotated[UserInfo, Depends(require_roles(ROLE_MANAGEMENT))]


async def _costs(state: AppState) -> DayCostResponse:
    cfg = state.settings
    return DayCostResponse(
        estimated_usd=day_estimate(await day_costs(state.audit), cfg),
        limit_usd=(await state.current_settings()).agent_daily_cost_limit_usd,
        mode=cfg.agent_model_mode,
    )


@router.get("/overview")
async def overview(state: StateDep, user: CurrentUser) -> OverviewResponse:
    counts = await state.workflows.cases.count_cases(user.areas)
    waiting = await state.approvals.count_pending(to_decider(user))
    problems = await state.audit.problems_since(user.areas, PROBLEM_HOURS)
    return OverviewResponse(
        cases=[CaseCountResponse(task=c.task, status=c.status, count=c.count) for c in counts],
        open_approvals=waiting,
        problems=[ProblemResponse(kind=p.kind, code=p.code, count=p.count) for p in problems],
        problem_hours=PROBLEM_HOURS,
        costs=await _costs(state) if ROLE_MANAGEMENT in user.roles else None,
    )


@router.get("/knowledge/status")
async def knowledge_status(state: StateDep, _: Management) -> list[SourceStatusResponse]:
    return [
        SourceStatusResponse(
            source=s.source,
            last_run_at=s.last_run_at,
            last_success_at=s.last_success_at,
            code=s.code,
            documents=s.documents,
            updated=s.updated,
            deleted=s.deleted,
            failed=s.failed,
        )
        for s in await state.knowledge.source_status()
    ]


@router.get("/pipelines")
async def pipelines(state: StateDep, _: Management) -> list[PipelineResponse]:
    return [
        PipelineResponse(
            system=p.system,
            direction=cast("Literal['read', 'write']", p.direction),
            last_run_at=p.last_run_at,
            code=p.code,
            duration_ms=p.duration_ms,
            last_ok_at=p.last_ok_at,
            last_error_at=p.last_error_at,
            last_error_code=p.last_error_code,
            failures=p.failures,
            failures_since=p.failures_since,
        )
        for p in await state.workflows.pipelines.list_status()
    ]
