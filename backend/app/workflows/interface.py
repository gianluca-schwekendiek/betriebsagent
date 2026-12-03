"""Public interface of the workflows module: cases, processes and the workflow engine.

Other modules import from this module only via this file. DBOS stays behind WorkflowEngine.
"""

from app.core.settings import Settings
from app.workflows.cases import (
    MAX_REQUEST_LENGTH,
    AccessOf,
    CaseConflictError,
    CaseDeletionBlockedError,
    CaseInfo,
    CaseNotFoundError,
    CaseRecords,
    CaseService,
    CaseSource,
    CaseStatus,
    InvalidRequestTextError,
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
    MAILBOX_USER,
    InvalidInvoiceFileError,
    InvoiceDetails,
    InvoiceService,
)
from app.workflows.runtime import WorkflowRuntime


def create_engine(settings: Settings) -> WorkflowEngine:
    """The engine used in operation. There must be only one per process."""
    return DbosEngine(settings)


__all__ = [
    "INVOICE_AREA",
    "ISSUE_TEXTS",
    "MAILBOX_USER",
    "MAX_REQUEST_LENGTH",
    "AccessOf",
    "CaseConflictError",
    "CaseDeletionBlockedError",
    "CaseInfo",
    "CaseNotFoundError",
    "CaseRecords",
    "CaseService",
    "CaseSource",
    "CaseStatus",
    "InvalidInvoiceFileError",
    "InvalidRequestTextError",
    "InvoiceDetails",
    "InvoiceService",
    "Process",
    "ProcessDefinition",
    "RunStep",
    "Step",
    "WorkflowEngine",
    "WorkflowRuntime",
    "WorkflowState",
    "create_engine",
]
