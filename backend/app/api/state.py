"""Objects shared by all requests, created in the lifespan."""

from dataclasses import dataclass

from app.approvals.interface import ApprovalService
from app.audit.interface import AuditService
from app.auth.interface import AuthService
from app.benchmark.interface import BenchmarkStore
from app.channels.interface import ConversationService, PhoneCalls, SlackLinks
from app.config.interface import ConfigService
from app.contacts.interface import ContactService
from app.core.db import Database
from app.core.settings import CurrentSettings, Settings
from app.knowledge.interface import ArticleRecords, ArticleSource, KnowledgeService
from app.privacy.interface import PrivacyService
from app.workflows.interface import WorkflowRuntime


@dataclass(frozen=True, slots=True)
class AppState:
    # The start values; `current_settings` adds those an admin changed (decision 0046).
    settings: Settings
    current_settings: CurrentSettings
    config: ConfigService
    db: Database
    auth: AuthService
    audit: AuditService
    approvals: ApprovalService
    workflows: WorkflowRuntime
    knowledge: KnowledgeService
    # Articles written in the interface and their source in the index (decision 0047).
    articles: ArticleRecords
    article_source: ArticleSource
    benchmark: BenchmarkStore
    privacy: PrivacyService
    # Levels per address or domain for answers to mails (decision 0063).
    contacts: ContactService
    conversations: ConversationService
    slack_links: SlackLinks
    # Whether the Slack channel runs: both tokens are present.
    slack_enabled: bool = False
    # Calls over sipgate Flow; None without the key for callers' numbers.
    phone: PhoneCalls | None = None
