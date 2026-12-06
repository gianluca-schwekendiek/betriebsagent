"""Dashboard (decision 0040): overview, knowledge sources and pipelines.

Only counts, times and codes, never content. The overview counts only the areas of the user;
knowledge sources and pipelines concern all areas and are for management only.
"""

from typing import Annotated, Final, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, status

from app.agent.interface import day_estimate
from app.api.costs import FREE_MODELS, day_costs
from app.api.schemas import (
    CaseCountResponse,
    DayCostResponse,
    DayResponse,
    LayoutRequest,
    LayoutResponse,
    OverviewResponse,
    PipelineResponse,
    ProblemResponse,
    RoleDefaultRequest,
    RoleDefaultResponse,
    SourceStatusResponse,
    TileModel,
)
from app.api.security import CurrentUser, StateDep, WritingUser, require_roles, to_decider
from app.api.state import AppState
from app.auth.interface import ROLE_MANAGEMENT, UserInfo
from app.dashboard.interface import (
    DASHBOARD_ROLES,
    DashboardService,
    InvalidLayoutError,
    LayoutInfo,
    RoleDefaultInfo,
    Tile,
)

router = APIRouter(tags=["dashboard"])

PROBLEM_HOURS: Final = 24
# The charts of the start page show one or four weeks and a bit (decision 0051).
HISTORY_DAYS: Final = (7, 30)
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


# ----- start pages (decision 0051) -------------------------------------------------------------


def _tile_models(tiles: tuple[Tile, ...]) -> list[TileModel]:
    return [TileModel(id=t.id, x=t.x, y=t.y, w=t.w, h=t.h) for t in tiles]


def _tiles(models: list[TileModel]) -> list[Tile]:
    return [Tile(id=m.id, x=m.x, y=m.y, w=m.w, h=m.h) for m in models]


def _layout(info: LayoutInfo, user: UserInfo) -> LayoutResponse:
    return LayoutResponse(
        tiles=_tile_models(info.tiles),
        allowed=list(info.allowed),
        source=info.source,
        may_manage=ROLE_MANAGEMENT in user.roles,
    )


def _role_default(info: RoleDefaultInfo) -> RoleDefaultResponse:
    return RoleDefaultResponse(
        role=info.role,
        tiles=_tile_models(info.tiles),
        allowed=list(info.allowed),
        changed=info.changed,
    )


def _invalid(exc: InvalidLayoutError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


@router.get("/dashboard/layout")
async def get_layout(state: StateDep, user: CurrentUser) -> LayoutResponse:
    return _layout(await DashboardService(state.db).layout_for(user.id, user.roles), user)


@router.put("/dashboard/layout")
async def save_layout(body: LayoutRequest, state: StateDep, user: WritingUser) -> LayoutResponse:
    try:
        info = await DashboardService(state.db).save_layout(user.id, user.roles, _tiles(body.tiles))
    except InvalidLayoutError as exc:
        raise _invalid(exc) from None
    return _layout(info, user)


@router.delete("/dashboard/layout")
async def reset_layout(state: StateDep, user: WritingUser) -> LayoutResponse:
    return _layout(await DashboardService(state.db).reset_layout(user.id, user.roles), user)


def _known_role(role: str) -> str:
    if role not in DASHBOARD_ROLES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Diese Rolle hat keine Startseite.")
    return role


@router.get("/dashboard/roles/{role}")
async def get_role_default(role: str, state: StateDep, _: Management) -> RoleDefaultResponse:
    return _role_default(await DashboardService(state.db).role_default(_known_role(role)))


@router.put("/dashboard/roles/{role}")
async def set_role_default(
    role: str, body: RoleDefaultRequest, state: StateDep, user: WritingUser
) -> RoleDefaultResponse:
    if ROLE_MANAGEMENT not in user.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Keine Berechtigung.")
    service = DashboardService(state.db)
    try:
        info = await service.set_role_default(_known_role(role), _tiles(body.tiles), body.allowed)
    except InvalidLayoutError as exc:
        raise _invalid(exc) from None
    return _role_default(info)


@router.get("/dashboard/history")
async def history(state: StateDep, user: CurrentUser, days: int = 7) -> list[DayResponse]:
    """Counts per day in the own areas; costs only for management (decision 0051)."""
    if days not in HISTORY_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Zeitraum: 7 oder 30 Tage.")
    counts = await state.audit.daily_counts(user.areas, days, FREE_MODELS)
    management = ROLE_MANAGEMENT in user.roles
    return [
        DayResponse(
            day=c.day,
            cases_created=c.cases_created,
            cases_completed=c.cases_completed,
            approved=c.approved,
            rejected=c.rejected,
            lapsed=c.lapsed,
            errors=c.errors,
            costs_usd=c.costs_usd if management else None,
        )
        for c in counts
    ]
