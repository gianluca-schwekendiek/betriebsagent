"""FastAPI application: lifespan, routers, error handling."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.agent.interface import ModelClient, create_model_client
from app.api.errors import add_error_handlers
from app.api.routes import auth as auth_routes
from app.api.routes import health as health_routes
from app.api.routes import work as work_routes
from app.api.state import AppState
from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService, SessionStageError
from app.core.db import Database, database_url
from app.core.logging import configure_logging
from app.core.settings import Settings, get_settings
from app.privacy.interface import PrivacyRuntime, PrivacyService
from app.workflows.interface import WorkflowEngine, WorkflowRuntime, create_engine


def create_app(
    settings: Settings | None = None,
    database: Database | None = None,
    *,
    engine: Callable[[Settings], WorkflowEngine] = create_engine,
    model_client: Callable[[Settings], ModelClient] = create_model_client,
) -> FastAPI:
    """Build the app. Tests pass their own settings, database, engine and model client."""
    cfg = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = database or Database(database_url(cfg))
        auth, audit, approvals = AuthService(db, cfg), AuditService(db), ApprovalService(db, cfg)
        workflows = WorkflowRuntime(db, cfg, approvals, model_client(cfg), engine(cfg))
        privacy_service = PrivacyService(db, auth, audit, approvals)
        privacy = PrivacyRuntime(
            privacy_service, workflows.delete_case, cfg.privacy_interval_seconds
        )
        app.state.services = AppState(
            settings=cfg,
            db=db,
            auth=auth,
            audit=audit,
            approvals=approvals,
            workflows=workflows,
            privacy=privacy_service,
        )
        try:
            # If the engine cannot start, the API does not start either.
            await workflows.start()
            try:
                await privacy.start()
                yield
            finally:
                await privacy.stop()
                await workflows.stop()
        finally:
            if database is None:
                await db.dispose()

    docs = cfg.app_env != "production"
    app = FastAPI(
        title="Business-Agent",
        lifespan=lifespan,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )

    @app.exception_handler(SessionStageError)
    async def stage_error(_: Request, __: SessionStageError) -> JSONResponse:
        return JSONResponse({"detail": "Dieser Anmeldeschritt ist nicht möglich."}, status_code=409)

    add_error_handlers(app)
    app.include_router(health_routes.router, prefix="/api/health")
    app.include_router(auth_routes.router, prefix="/api/auth")
    app.include_router(work_routes.router, prefix="/api")
    return app
