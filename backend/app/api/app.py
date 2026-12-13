"""FastAPI application: lifespan, routers, error handling."""

import logging
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Final

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.agent.interface import (
    AgentAccess,
    CurrentAssignees,
    DayCosts,
    ModelClient,
    SpentToday,
    check_cost_limit,
    create_embedder,
    create_model_client,
)
from app.api.costs import day_costs
from app.api.errors import add_error_handlers
from app.api.routes import auth as auth_routes
from app.api.routes import benchmark as benchmark_routes
from app.api.routes import chat as chat_routes
from app.api.routes import config as config_routes
from app.api.routes import connections as connection_routes
from app.api.routes import contacts as contact_routes
from app.api.routes import dashboard as dashboard_routes
from app.api.routes import health as health_routes
from app.api.routes import invoices as invoice_routes
from app.api.routes import knowledge as knowledge_routes
from app.api.routes import live as live_routes
from app.api.routes import mail as mail_routes
from app.api.routes import phone as phone_routes
from app.api.routes import work as work_routes
from app.api.state import AppState
from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService, SessionStageError
from app.benchmark.interface import BenchmarkStore
from app.channels.interface import (
    HMAC_KEY,
    AccountNotActiveError,
    ConversationRuntime,
    ConversationService,
    PhoneCalls,
    SlackLinks,
    SlackRuntime,
    phone_conversations,
)
from app.config.interface import ConfigService
from app.contacts.interface import ContactService
from app.core.db import Database, database_url
from app.core.logging import configure_logging
from app.core.settings import CurrentSettings, SecretNotFoundError, Settings, get_settings
from app.knowledge.interface import (
    MAIL_SOURCES,
    TICKET_SOURCES,
    ArticleRecords,
    KnowledgeRuntime,
    KnowledgeService,
    SenderMails,
    article_source,
    file_source,
    mail_source,
    ticket_source,
)
from app.privacy.interface import AccountNotAvailableError, PrivacyRuntime, PrivacyService
from app.sandbox.interface import create_sandbox
from app.workflows.interface import (
    ConnectionService,
    MailAccessOf,
    WorkflowEngine,
    WorkflowRuntime,
    create_engine,
)

log = logging.getLogger("app.api")


def _costs_of_the_day(audit: AuditService) -> SpentToday:
    """Reads the model costs of the day for the daily limit (decision 0032)."""

    async def spent_today() -> DayCosts:
        return await day_costs(audit)

    return spent_today


def _assignee_names(approvals: ApprovalService) -> CurrentAssignees:
    """The names the triage agent may propose, as configured now (decision 0046)."""

    async def names() -> list[str]:
        return list((await approvals.current_policy()).assignees)

    return names


class _Chat:
    """Web chat, Slack and phone: conversations, their follow-up loops and the Slack connection."""

    def __init__(  # noqa: PLR0917
        self,
        cfg: Settings,
        db: Database,
        workflows: WorkflowRuntime,
        approvals: ApprovalService,
        auth: AuthService,
        privacy: PrivacyService,
        *,
        current: CurrentSettings,
    ) -> None:
        @asynccontextmanager
        async def keep_account(user_id: uuid.UUID) -> AsyncIterator[None]:
            try:
                async with privacy.keep_account(user_id):
                    yield
            except AccountNotAvailableError:
                raise AccountNotActiveError from None

        self.conversations = ConversationService(
            db,
            cfg,
            workflows.cases,
            approvals,
            wake=workflows.wake,
            keep_account=keep_account,
            current=current,
        )
        self.runtime = ConversationRuntime(self.conversations, cfg.chat_follow_seconds)
        self.links = SlackLinks(db)
        self.slack = SlackRuntime(
            cfg,
            self.conversations,
            self.links,
            auth,
            approvals,
            wake=workflows.wake,
            interval_seconds=cfg.chat_follow_seconds,
        )
        # Calls (decision 0038): their own conversations, followed by their own loop.
        phone_chats = phone_conversations(
            db, cfg, workflows.cases, approvals, wake=workflows.wake, current=current
        )
        self.phone_runtime = ConversationRuntime(phone_chats, cfg.chat_follow_seconds)
        self.phone = _phone_calls(cfg, db, phone_chats)

    async def start(self) -> None:
        await self.runtime.start()
        await self.phone_runtime.start()
        await self.slack.start()

    async def stop(self) -> None:
        await self.slack.stop()
        await self.phone_runtime.stop()
        await self.runtime.stop()


_ROUTERS: Final = (
    (health_routes.router, "/api/health"),
    (auth_routes.router, "/api/auth"),
    (work_routes.router, "/api"),
    (chat_routes.router, "/api"),
    (config_routes.router, "/api"),
    (invoice_routes.router, "/api"),
    (phone_routes.router, "/api/phone"),
    (dashboard_routes.router, "/api"),
    (connection_routes.router, "/api"),
    (knowledge_routes.router, "/api"),
    (mail_routes.router, "/api"),
    (contact_routes.router, "/api"),
    (live_routes.router, "/api"),
    (benchmark_routes.router, "/api/benchmark"),
)


def _mail_access(contacts: ContactService) -> MailAccessOf:
    """An answer to a mail reads with the sender's rights (decision 0063); None: blocked."""

    async def mail_access_of(sender: str, authenticated: bool) -> AgentAccess | None:
        found = await contacts.access_for(sender, authenticated)
        if found.level == "blocked":
            return None
        return AgentAccess(
            external=True, customer_id=found.customer_id, correspondent=sender.strip().lower()
        )

    return mail_access_of


def _phone_calls(cfg: Settings, db: Database, chats: ConversationService) -> PhoneCalls | None:
    """Without the key for callers' numbers (init-secrets), the phone stays off."""
    try:
        key = cfg.read_secret(HMAC_KEY).get_secret_value().encode()
    except SecretNotFoundError:
        log.warning("phone is off: the key for callers' numbers is missing")
        return None
    return PhoneCalls(db, cfg, chats, key)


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
        config = ConfigService(db)

        async def current_settings() -> Settings:
            return await config.current(cfg)

        auth, audit = AuthService(db, cfg), AuditService(db)
        # Approvals keep their own ticket system while it is set up (decisions 0030, 0053); the
        # tickets of every set-up system are in the knowledge. The connections are only read here.
        available = ConnectionService(db, cfg).available_systems
        approvals = ApprovalService(db, cfg, current_settings, usable=available)
        embedder = create_embedder(cfg)
        knowledge_service = KnowledgeService(db, cfg, embedder)
        articles = article_source(db)
        knowledge = KnowledgeRuntime(
            knowledge_service,
            [
                (file_source(cfg), cfg.knowledge_sync_minutes_files),
                *(
                    (ticket_source(cfg, system, available), cfg.knowledge_sync_minutes_tickets)
                    for system in TICKET_SOURCES
                ),
                # The mails of every set-up mailbox of the agent (decision 0060).
                *(
                    (mail_source(cfg, system, available, db), cfg.knowledge_sync_minutes_mails)
                    for system in MAIL_SOURCES
                ),
                (articles, cfg.knowledge_sync_minutes_articles),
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
                spent_today=_costs_of_the_day(audit),
                current=current_settings,
                current_assignees=_assignee_names(approvals),
            )

        async def access_of(user_id: uuid.UUID) -> AgentAccess | None:
            user = await auth.get_user_info(user_id)
            return None if user is None else AgentAccess(roles=user.roles, areas=user.areas)

        contacts = ContactService(db)

        workflows = WorkflowRuntime(
            db,
            cfg,
            approvals,
            client,
            engine(cfg),
            access_of=access_of,
            mail_access_of=_mail_access(contacts),
            # Files of unknown origin go only to the separate runner (decision 0036).
            sandbox=create_sandbox(cfg),
            # Tests never reach the mailbox pipeline.
            read_mailbox=cfg.app_env != "test",
            current=current_settings,
        )
        privacy_service = PrivacyService(db, auth, audit, approvals, SenderMails(db, cfg))
        privacy = PrivacyRuntime(
            privacy_service, workflows.delete_case, cfg.privacy_interval_seconds
        )
        chat = _Chat(cfg, db, workflows, approvals, auth, privacy_service, current=current_settings)
        app.state.services = AppState(
            settings=cfg,
            current_settings=current_settings,
            config=config,
            db=db,
            auth=auth,
            audit=audit,
            approvals=approvals,
            workflows=workflows,
            knowledge=knowledge_service,
            articles=ArticleRecords(db, cfg),
            article_source=articles,
            benchmark=BenchmarkStore(db),
            privacy=privacy_service,
            contacts=contacts,
            conversations=chat.conversations,
            slack_links=chat.links,
            slack_enabled=chat.slack.enabled,
            phone=chat.phone,
        )
        try:
            # If the engine cannot start, the API does not start either.
            await workflows.start()
            try:
                await privacy.start()
                await knowledge.start()
                await chat.start()
                yield
            finally:
                await chat.stop()
                await knowledge.stop()
                await privacy.stop()
                await workflows.stop()
        finally:
            if database is None:
                await db.dispose()

    docs = cfg.app_env != "production"
    app = FastAPI(
        title="Betriebsagent",
        lifespan=lifespan,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )

    @app.exception_handler(SessionStageError)
    async def stage_error(_: Request, __: SessionStageError) -> JSONResponse:
        return JSONResponse({"detail": "Dieser Anmeldeschritt ist nicht möglich."}, status_code=409)

    add_error_handlers(app)
    for router, prefix in _ROUTERS:
        app.include_router(router, prefix=prefix)
    return app
