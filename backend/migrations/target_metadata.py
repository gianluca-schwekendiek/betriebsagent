"""Registry of all module metadata handled by Alembic (one schema per module)."""

from sqlalchemy import MetaData

from app.approvals.models import ApprovalsBase
from app.audit.models import AuditBase
from app.auth.models import AuthBase
from app.benchmark.models import BenchmarkBase
from app.channels.models import ChannelsBase
from app.config.models import ConfigBase
from app.connectors.models import ConnectorsBase
from app.contacts.models import ContactsBase
from app.dashboard.models import DashboardBase
from app.knowledge.models import KnowledgeBase
from app.privacy.models import PrivacyBase
from app.workflows.models import WorkflowsBase

TARGET_METADATA: list[MetaData] = [
    AuthBase.metadata,
    AuditBase.metadata,
    ApprovalsBase.metadata,
    WorkflowsBase.metadata,
    PrivacyBase.metadata,
    KnowledgeBase.metadata,
    ChannelsBase.metadata,
    ConnectorsBase.metadata,
    BenchmarkBase.metadata,
    ConfigBase.metadata,
    DashboardBase.metadata,
    ContactsBase.metadata,
]
MODULE_SCHEMAS: frozenset[str] = frozenset(m.schema for m in TARGET_METADATA if m.schema)
