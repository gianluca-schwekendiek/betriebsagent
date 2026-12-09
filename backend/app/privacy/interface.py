"""Public interface of the privacy module: retention, export and erasure per person.

It uses the interfaces of other modules; no business module may import it. Only the API starts it.
"""

from app.privacy.service import (
    ACCOUNT_NOT_ACTIVE,
    ARTICLES,
    BLOCKED_BY_EXECUTION,
    CASES,
    MAILS,
    RETENTION_TYPES,
    SETTINGS_HISTORY,
    AccountNotAvailableError,
    DeleteCase,
    JobInfo,
    JobStatus,
    MailIndex,
    PrivacyRuntime,
    PrivacyService,
    RetentionType,
)

__all__ = [
    "ACCOUNT_NOT_ACTIVE",
    "ARTICLES",
    "BLOCKED_BY_EXECUTION",
    "CASES",
    "MAILS",
    "RETENTION_TYPES",
    "SETTINGS_HISTORY",
    "AccountNotAvailableError",
    "DeleteCase",
    "JobInfo",
    "JobStatus",
    "MailIndex",
    "PrivacyRuntime",
    "PrivacyService",
    "RetentionType",
]
