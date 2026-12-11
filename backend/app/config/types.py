"""Data types and errors of the config module (re-exported by app.config.interface)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

# The values an admin may change while the API runs (decisions 0034, 0046, 0055). The names are
# those of `Settings`; the retention period lives in the privacy module and is only recorded here.
ConfigKey = Literal[
    "ticket_system",
    "ticket_assignees",
    "ticket_assignees_jira",
    "ticket_assignees_zammad",
    "crm_system",
    "erp_system",
    "accounting_system",
    "mail_system",
    "invoice_accounts_lexware",
    "agent_daily_cost_limit_usd",
    "eur_per_usd",
    "chat_history_messages",
    "chat_history_chars",
]
CONFIG_KEYS: Final[tuple[ConfigKey, ...]] = (
    "ticket_system",
    "ticket_assignees",
    "ticket_assignees_jira",
    "ticket_assignees_zammad",
    "crm_system",
    "erp_system",
    "accounting_system",
    "mail_system",
    "invoice_accounts_lexware",
    "agent_daily_cost_limit_usd",
    "eur_per_usd",
    "chat_history_messages",
    "chat_history_chars",
)
RETENTION_KEY: Final = "retention_days"
# Periods of articles and of this history itself (decision 0049), also kept by privacy.
ARTICLE_RETENTION_KEY: Final = "retention_days_articles"
SETTINGS_RETENTION_KEY: Final = "retention_days_settings_history"
# Closed cases of the task `mail` (decision 0060), also kept by privacy.
MAIL_RETENTION_KEY: Final = "retention_days_mails"
ChangeAction = Literal["set", "reset"]


class ConfigError(Exception):
    """Base class of all config errors."""


class InvalidConfigValueError(ConfigError):
    """The value breaks the rules that also apply at the start. The message is for the person."""


class ConfigConflictError(ConfigError):
    """Someone changed the value since the page showed it."""


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredValue:
    """A value an admin changed; without one, the start value applies."""

    value: str
    changed_by: uuid.UUID | None
    changed_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class Change:
    """One entry of the history."""

    id: uuid.UUID
    key: str
    action: ChangeAction
    old_value: str
    new_value: str
    changed_by: uuid.UUID | None
    changed_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class AssigneeErasure:
    """The result of erasing a person of TICKET_ASSIGNEES. The start value in `.env` cannot be
    changed by the app: `in_start_value` says whether it still names the person."""

    removed_from_current: bool
    history_entries: int
    in_start_value: bool
