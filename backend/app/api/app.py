"""FastAPI application: lifespan, routers, error handling."""

import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.agent.interface import (
    SCRIPTED_MODEL_NAME,
    AgentAccess,
    DayCosts,
    ModelClient,
    ScriptedEmbedder,
    check_cost_limit,
    create_embedder,
    create_model_client,
)
from app.api.errors import add_error_handlers
from app.api.routes import auth as auth_routes
from app.api.routes import chat as chat_routes
from app.api.routes import health as health_routes
from app.api.routes import work as work_routes
from app.api.state import AppState
from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService, SessionStageError
from app.channels.interface import ConversationRuntime, ConversationService
from app.core.db import Database, database_url
from app.core.logging import configure_logging
from app.core.settings import Settings, get_settings
from app.knowledge.interface import (
    KnowledgeRuntime,
    KnowledgeService,
    file_source,
    ticket_source,
)
from app.privacy.interface import PrivacyRuntime, PrivacyService
from app.workflows.interface import WorkflowEngine, WorkflowRuntime, create_engine


def create_app(
    settings: Settings | None = None,
    database: Database | None = None,
    *,
    engine: Callable[[Settings], WorkflowEngine] = create_engine,
    model_client: Callable[[Settings], ModelClient] | None = None,
) -> FastAPI:
    """Build the app. Tests pass their own settings, database, engine and model client.

    Without a model client, the agent searches the knowledge base with the same embedder that
    the background sync uses.
    """
    cfg = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = database or Database(database_url(cfg))
        auth, audit, approvals = AuthService(db, cfg), AuditService(db), ApprovalService(db, cfg)
        embedder = create_embedder(cfg)
        knowledge_service = KnowledgeService(db, cfg, embedder)
        # The scripted models cost nothing and report no tokens.
        free_models = (SCRIPTED_MODEL_NAME, ScriptedEmbedder().model)

        async def spent_today() -> DayCosts:
            costs = await audit.model_costs_today(free_models)
            return DayCosts(
                priced_usd=costs.priced_usd,
                unpriced_input_tokens=costs.unpriced_input_tokens,
                unpriced_output_tokens=costs.unpriced_output_tokens,
                unmeasured_calls=costs.unmeasured_calls,
            )

        knowledge = KnowledgeRuntime(
            knowledge_service,
            [
                (file_source(cfg), cfg.knowledge_sync_minutes_files),
                (ticket_source(cfg), cfg.knowledge_sync_minutes_tickets),
            ]
            if cfg.knowledge_sync_enabled
            else [],
        )
        if model_client is not None:
            client = model_client(cfg)
        else:
            check_cost_limit(cfg)
            client = create_model_client(
                cfg,
                knowledge_service,
                embedder,
                spent_today=spent_today,
                assignees=list(approvals.policy.assignees),
            )

        async def access_of(user_id: uuid.UUID) -> AgentAccess | None:
            user = await auth.get_user_info(user_id)
            return None if user is None else AgentAccess(roles=user.roles, areas=user.areas)

        workflows = WorkflowRuntime(db, cfg, approvals, client, engine(cfg), access_of=access_of)
        privacy_service = PrivacyService(db, auth, audit, approvals)
        privacy = PrivacyRuntime(
            privacy_service, workflows.delete_case, cfg.privacy_interval_seconds
        )
        conversations = ConversationService(
            db,
            cfg,
            workflows.cases,
            approvals,
            wake=workflows.wake,
            keep_account=privacy_service.keep_account,
        )
        conversation_runtime = ConversationRuntime(conversations, cfg.chat_follow_seconds)
        app.state.services = AppState(
            settings=cfg,
            db=db,
            auth=auth,
            audit=audit,
            approvals=approvals,
            workflows=workflows,
            privacy=privacy_service,
            conversations=conversations,
        )
        try:
            # If the engine cannot start, the API does not start either.
            await workflows.start()
            try:
                await privacy.start()
                await knowledge.start()
                await conversation_runtime.start()
                yield
            finally:
                await conversation_runtime.stop()
                await knowledge.stop()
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
    app.include_router(chat_routes.router, prefix="/api")
    return app
