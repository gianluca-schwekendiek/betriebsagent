"""Health endpoints for Docker health checks and monitoring."""

from fastapi import APIRouter, Response, status

from app.api.security import StateDep

router = APIRouter(tags=["health"])


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(state: StateDep, response: Response) -> dict[str, str]:
    if await state.db.is_reachable():
        return {"status": "ok"}
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "unavailable"}
