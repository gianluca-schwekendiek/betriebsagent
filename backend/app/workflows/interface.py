"""Public interface of the workflows module: cases, processes and the workflow engine.

Other modules import from this module only via this file. DBOS stays behind WorkflowEngine.
"""

from app.connectors.interface import (
    ConnectionInfo,
    ConnectionNotOfferedError,
    ConnectionRecords,
    ConnectionService,
    FieldInfo,
    InvalidConnectionError,
    PipelineInfo,
    TemplateInfo,
    UnknownTemplateError,
)
from app.core.settings import Settings
from app.workflows.cases import (
    MAX_REQUEST_LENGTH,
    AccessOf,
    CaseConflictError,
    CaseCount,
    CaseDeletionBlockedError,
    CaseInfo,
    CaseNotFoundError,
    CaseRecords,
    CaseService,
    CaseSource,
    CaseStatus,
    DailyLimitReachedError,
    InvalidRequestTextError,
    MailAccessOf,
)
from app.workflows.customers import (
    CrmNotAvailableError,
    Customer,
    CustomerDirectory,
    CustomerNotFoundError,
)
from app.workflows.dbos_engine import DbosEngine
from app.workflows.engine import (
    Process,
    ProcessDefinition,
    RunStep,
    Step,
    WorkflowEngine,
    WorkflowState,
)
from app.workflows.invoice_checks import ISSUE_TEXTS
from app.workflows.invoices import (
    INVOICE_AREA,
    INVOICE_TASK,
    MAILBOX_USER,
    InvalidInvoiceFileError,
    InvoiceDetails,
    InvoiceService,
)
from app.workflows.mail import MailboxNotAvailableError, MailNotFoundError, MailService
from app.workflows.runtime import WorkflowRuntime


def create_engine(settings: Settings) -> WorkflowEngine:
    """The engine used in operation. There must be only one per process."""
    return DbosEngine(settings)


# The largest invoice file that is accepted, as in the pipelines and the mock systems.
MAX_INVOICE_BYTES = 5_000_000

__all__ = [
    "INVOICE_AREA",
    "INVOICE_TASK",
    "ISSUE_TEXTS",
    "MAILBOX_USER",
    "MAX_INVOICE_BYTES",
    "MAX_REQUEST_LENGTH",
    "AccessOf",
    "CaseConflictError",
    "CaseCount",
    "CaseDeletionBlockedError",
    "CaseInfo",
    "CaseNotFoundError",
    "CaseRecords",
    "CaseService",
    "CaseSource",
    "CaseStatus",
    "ConnectionInfo",
    "ConnectionNotOfferedError",
    "ConnectionRecords",
    "ConnectionService",
    "CrmNotAvailableError",
    "Customer",
    "CustomerDirectory",
    "CustomerNotFoundError",
    "DailyLimitReachedError",
    "FieldInfo",
    "InvalidConnectionError",
    "InvalidInvoiceFileError",
    "InvalidRequestTextError",
    "InvoiceDetails",
    "InvoiceService",
    "MailAccessOf",
    "MailNotFoundError",
    "MailService",
    "MailboxNotAvailableError",
    "PipelineInfo",
    "Process",
    "ProcessDefinition",
    "RunStep",
    "Step",
    "TemplateInfo",
    "UnknownTemplateError",
    "WorkflowEngine",
    "WorkflowRuntime",
    "WorkflowState",
    "create_engine",
]
