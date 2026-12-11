"""Public interface of the audit module: the append-only history of every case.

Other modules import from this module only via this file. `append_event` joins the caller's
transaction: if the event cannot be stored, the change it describes is rolled back too.
"""

from app.audit.service import (
    Actor,
    AuditService,
    CaseCost,
    DayCount,
    EventConflictError,
    ModelCosts,
    ModelUsage,
    NewEvent,
    ProblemCount,
    RecordedEvent,
    append_event,
    event_id,
)

__all__ = [
    "Actor",
    "AuditService",
    "CaseCost",
    "DayCount",
    "EventConflictError",
    "ModelCosts",
    "ModelUsage",
    "NewEvent",
    "ProblemCount",
    "RecordedEvent",
    "append_event",
    "event_id",
]
