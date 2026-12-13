"""Data types and errors of the approvals module (re-exported by app.approvals.interface)."""

import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal

from app.approvals.actions import Action

ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "cancelled"]
DecisionKind = Literal["approve", "change", "reject"]
Outcome = Literal["executed", "not_executed", "unknown"]
Resolution = Literal["executed", "not_executed"]

# Requests from the agent's mailbox belong to no person: this fixed ID has no account and cannot
# sign in.
MAILBOX_REQUESTER: Final = uuid.UUID("5e0b7a1e-0000-4000-8000-00000000ba11")


class ApprovalError(Exception):
    """Base class of all approval errors."""


class ApprovalNotFoundError(ApprovalError):
    """The approval does not exist or belongs to an area of other users."""


class NotAllowedError(ApprovalError):
    """The user may see the approval but has no role that may decide about it."""


class ApprovalConflictError(ApprovalError):
    """The approval changed in the meantime or does not allow this step. `code` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ExecutionNotAllowedError(ApprovalError):
    """There is no approval for this execution."""


class DeletionBlockedError(ApprovalError):
    """An execution is running, or its outcome is unknown and not resolved."""


@dataclass(frozen=True, slots=True, kw_only=True)
class DecisionTimes:
    """How quickly people decided in a period (11.12.2026): the number of decisions and the median
    time from the request to the decision; None without a decision."""

    decided: int
    median_minutes: float | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Decider:
    """A signed-in user with current rights. Never built from data sent by the client."""

    user_id: uuid.UUID
    roles: frozenset[str]
    areas: frozenset[str]


@dataclass(frozen=True, slots=True, kw_only=True)
class NewApproval:
    case_id: uuid.UUID
    run_no: int
    area: str
    action: str
    system: str
    args: Mapping[str, Any]
    reason: str
    requested_by: uuid.UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class Decision:
    """`fingerprint` identifies the proposal the user saw; `args` only belong to a change."""

    kind: DecisionKind
    fingerprint: str
    args: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolutionRequest:
    resolution: Resolution
    reason: str
    external_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovedAction:
    """What the executor performs. The values come from the database and were checked again."""

    approval_id: uuid.UUID
    case_id: uuid.UUID
    action: str
    system: str
    args: Action
    # A booking: what the system books the approved account on (decision 0055); None otherwise.
    account_ref: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PerformResult:
    """`code` is a short technical code without content."""

    outcome: Outcome
    code: str
    external_id: str | None = None


Perform = Callable[[ApprovedAction], Awaitable[PerformResult]]


@dataclass(frozen=True, slots=True, kw_only=True)
class ExecutionInfo:
    started_at: datetime
    deadline_at: datetime
    outcome: Outcome | None
    outcome_code: str | None
    external_id: str | None
    finished_at: datetime | None
    resolution: Resolution | None
    resolution_reason: str | None
    resolved_by: uuid.UUID | None
    resolved_at: datetime | None
    late_outcome: Outcome | None
    late_external_id: str | None

    @property
    def final_outcome(self) -> Outcome | None:
        """The resolution by a person takes precedence."""
        return self.resolution or self.outcome


@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovalInfo:
    id: uuid.UUID
    case_id: uuid.UUID
    area: str
    action: str
    action_version: int
    system: str
    proposed_args: dict[str, Any]
    approved_args: dict[str, Any] | None
    fingerprint: str
    reason: str
    status: ApprovalStatus
    requested_by: uuid.UUID
    created_at: datetime
    expires_at: datetime
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    execute_until: datetime | None
    execution: ExecutionInfo | None


@dataclass(frozen=True, slots=True, kw_only=True)
class UnsettledApproval:
    """A decided, expired or cancelled approval whose state the case does not reflect yet."""

    id: uuid.UUID
    case_id: uuid.UUID
    status: ApprovalStatus
    has_execution: bool
    final_outcome: Outcome | None
