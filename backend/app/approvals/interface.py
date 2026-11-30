"""Public interface of the approvals module.

Other modules import from this module only via this file. External writes run only through
`ApprovalService.execute_once`, which performs an approved action at most once.
"""

from app.approvals.actions import (
    ACTION_RULES,
    CREATE_TICKET,
    ActionName,
    CreateTicketAction,
    InvalidActionError,
    UnknownActionVersionError,
    validate_action,
)
from app.approvals.service import ApprovalService, approval_id_for, may_decide
from app.approvals.types import (
    ApprovalConflictError,
    ApprovalError,
    ApprovalInfo,
    ApprovalNotFoundError,
    ApprovalStatus,
    ApprovedAction,
    Decider,
    Decision,
    DecisionKind,
    DeletionBlockedError,
    ExecutionInfo,
    ExecutionNotAllowedError,
    NewApproval,
    NotAllowedError,
    Outcome,
    Perform,
    PerformResult,
    Resolution,
    ResolutionRequest,
    UnsettledApproval,
)

__all__ = [
    "ACTION_RULES",
    "CREATE_TICKET",
    "ActionName",
    "ApprovalConflictError",
    "ApprovalError",
    "ApprovalInfo",
    "ApprovalNotFoundError",
    "ApprovalService",
    "ApprovalStatus",
    "ApprovedAction",
    "CreateTicketAction",
    "Decider",
    "Decision",
    "DecisionKind",
    "DeletionBlockedError",
    "ExecutionInfo",
    "ExecutionNotAllowedError",
    "InvalidActionError",
    "NewApproval",
    "NotAllowedError",
    "Outcome",
    "Perform",
    "PerformResult",
    "Resolution",
    "ResolutionRequest",
    "UnknownActionVersionError",
    "UnsettledApproval",
    "approval_id_for",
    "may_decide",
    "validate_action",
]
