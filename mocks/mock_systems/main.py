"""Entry point: `uvicorn --factory mock_systems.main:create_app`. Compose network only."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from mock_systems.config import MockSettings
from mock_systems.deps import SessionsDep, require_token
from mock_systems.routers import (
    accounting,
    crm,
    erp,
    erpnext,
    gmail,
    hubspot,
    lexware,
    mail,
    tickets,
    zammad,
)


def create_app(settings: MockSettings | None = None) -> FastAPI:
    cfg = settings or MockSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_async_engine(cfg.database_url(), pool_pre_ping=True)
        app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
        app.state.token = cfg.read_secret("mocks_api_token")
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Mock systems", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )

    @app.get("/health/ready")
    async def ready(sessions: SessionsDep) -> dict[str, str]:
        async with sessions() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    for module in (crm, erp, accounting, tickets, mail):
        app.include_router(module.router, dependencies=[Depends(require_token)])
    # Zammad checks its own header (Authorization: Token token=…), like the real system.
    app.include_router(zammad.router)
    # ERPNext likewise (Authorization: token <key>:<secret>, decision 0055).
    app.include_router(erpnext.router)
    # HubSpot likewise (Authorization: Bearer <service key>, decision 0055).
    app.include_router(hubspot.router)
    # Lexware Office likewise (Authorization: Bearer <API key>, decision 0055).
    app.include_router(lexware.router)
    # Gmail (decision 0060): the sign-in without a check, the API with a Bearer token, the test
    # helper with the mocks' own header.
    app.include_router(gmail.sign_in)
    app.include_router(gmail.router)
    app.include_router(gmail.test_router)
    return app
