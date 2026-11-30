"""Settings from environment variables; secrets are read from files in the secrets directory."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class SecretNotFoundError(RuntimeError):
    """An expected secret file is missing or empty."""


class Settings(BaseSettings):
    """Backend configuration. Field names match the environment variables (case-insensitive)."""

    model_config = SettingsConfigDict(extra="ignore", frozen=True)

    app_env: Literal["local", "test", "production"] = "local"
    app_public_origin: str = "https://localhost:8443"
    app_secrets_dir: Path = Path("/run/secrets")
    db_host: str = "postgres"
    db_port: int = 5432
    db_name: str = "business_agent"
    db_user: str = "app"
    workflow_db_name: str = "business_agent_dbos"
    workflow_db_pool_size: int = 5
    session_idle_minutes: int = 30
    session_absolute_hours: int = 8
    pre_auth_minutes: int = 10
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    n8n_base_url: str = "http://n8n:5678"
    connector_timeout_seconds: float = 30.0
    approval_valid_days: int = 7
    approval_execute_minutes: int = 60
    # Limit for the whole external call. Without a stored result after execution_claim_seconds,
    # the outcome is unknown; only then can a person resolve it.
    execution_timeout_seconds: float = 40.0
    execution_claim_seconds: float = 120.0

    def read_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<app_secrets_dir>/<name>`."""
        path = self.app_secrets_dir / name
        try:
            value = path.read_text(encoding="utf-8").strip()
        except FileNotFoundError as exc:
            raise SecretNotFoundError(name) from exc
        if not value:
            raise SecretNotFoundError(name)
        return SecretStr(value)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
