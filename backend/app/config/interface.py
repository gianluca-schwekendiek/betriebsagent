"""Public interface of the config module: operating values an admin changed, with history.

Only the API and the privacy module use it. Other modules get the current values as a function
from the API (`CurrentSettings`), so none of them imports this module (decision 0046).
"""

from app.config.keys import normalize, start_text
from app.config.service import ConfigService
from app.config.types import (
    ARTICLE_RETENTION_KEY,
    CONFIG_KEYS,
    MAIL_RETENTION_KEY,
    RETENTION_KEY,
    SETTINGS_RETENTION_KEY,
    AssigneeErasure,
    Change,
    ConfigConflictError,
    ConfigError,
    ConfigKey,
    InvalidConfigValueError,
    StoredValue,
)

__all__ = [
    "ARTICLE_RETENTION_KEY",
    "CONFIG_KEYS",
    "MAIL_RETENTION_KEY",
    "RETENTION_KEY",
    "SETTINGS_RETENTION_KEY",
    "AssigneeErasure",
    "Change",
    "ConfigConflictError",
    "ConfigError",
    "ConfigKey",
    "ConfigService",
    "InvalidConfigValueError",
    "StoredValue",
    "normalize",
    "start_text",
]
