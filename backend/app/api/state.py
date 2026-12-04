"""Objects shared by all requests, created in the lifespan."""

from dataclasses import dataclass

from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService
from app.benchmark.interface import BenchmarkStore
from app.channels.interface import ConversationService, PhoneCalls, SlackLinks
from app.core.db import Database
from app.core.settings import Settings
from app.knowledge.interface import KnowledgeService
from app.privacy.interface import PrivacyService
from app.workflows.interface import WorkflowRuntime


@dataclass(frozen=True, slots=True)
class AppState:
    settings: Settings
    db: Database
    auth: AuthService
    audit: AuditService
    approvals: ApprovalService
    workflows: WorkflowRuntime
    knowledge: KnowledgeService
    benchmark: BenchmarkStore
    privacy: PrivacyService
    conversations: ConversationService
    slack_links: SlackLinks
    # Whether the Slack channel runs: both tokens are present.
    slack_enabled: bool = False
    # Calls over sipgate Flow; None without the key for callers' numbers.
    phone: PhoneCalls | None = None
