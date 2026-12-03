"""Settings from environment variables; secrets are read from files in the secrets directory."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SecretNotFoundError(RuntimeError):
    """An expected secret file is missing or empty."""


def _read_secret_file(directory: Path, name: str) -> SecretStr:
    try:
        value = (directory / name).read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise SecretNotFoundError(name) from exc
    if not value:
        raise SecretNotFoundError(name)
    return SecretStr(value)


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
    # The one ticket system that ticket actions write to and the agent reads tickets from.
    ticket_system: Literal["mock-tickets", "jira"] = "mock-tickets"
    # People tickets may be assigned to: comma-separated `name=id` pairs. Empty means the mock team
    # for mock-tickets and nobody for Jira.
    ticket_assignees: str = ""
    # Incoming invoices (milestone 6): expense accounts as number=name pairs; empty: the accounts
    # of the test company. Tolerance against the purchase order, and the payment term used when an
    # invoice names no due date.
    invoice_accounts: str = ""
    invoice_po_tolerance_percent: Decimal = Decimal(2)
    invoice_payment_days: int = 30
    # How often the API reads the agent's mailbox.
    mailbox_poll_seconds: float = 60.0
    approval_valid_days: int = 7
    approval_execute_minutes: int = 60
    # Limit for the whole external call. Without a stored result after execution_claim_seconds,
    # the outcome is unknown; only then can a person resolve it.
    execution_timeout_seconds: float = 40.0
    execution_claim_seconds: float = 120.0
    dispatcher_interval_seconds: float = 5.0
    proposal_max_recoveries: int = 3
    # How often the API looks for erasure jobs and the daily deletion run.
    privacy_interval_seconds: float = 5.0
    agent_model_mode: Literal["disabled", "scripted", "bedrock"] = "disabled"
    # Limits per agent run: model requests, tool calls and output tokens per response.
    agent_request_limit: int = 6
    agent_tool_call_limit: int = 10
    agent_max_output_tokens: int = 2_000
    # Estimated model costs per day (UTC) in USD. Required in bedrock mode: the API does not start
    # without it. Reached: no further model call that day, a person takes over.
    agent_daily_cost_limit_usd: Decimal | None = None
    # Price per million tokens for calls without an estimate; default: Haiku 4.5 in the EU profile
    # as measured on 02.12.2026 (docs/STATUS.md).
    agent_fallback_input_usd_per_mtok: Decimal = Decimal("1.10")
    agent_fallback_output_usd_per_mtok: Decimal = Decimal("5.50")
    bedrock_region: str = "eu-central-1"
    # Model for every task without its own entry.
    bedrock_model: str = "eu.anthropic.claude-haiku-5-5"
    # Model per task; empty means bedrock_model.
    bedrock_model_support: str = ""
    bedrock_model_triage: str = ""
    bedrock_model_invoice: str = ""
    # Comma-separated inference profiles that tasks may use; empty means the tested default list
    # in app.agent.providers.
    bedrock_allowed_models: str = ""
    # Embeddings for the knowledge base: a model in Frankfurt or an EU profile.
    bedrock_embedding_model: str = "amazon.titan-embed-text-v2:0"
    # Comma-separated; empty means the tested default list in app.agent.embeddings.
    bedrock_allowed_embedding_models: str = ""
    bedrock_embedding_dimensions: int = 1_024
    # Separate from app_secrets_dir, which other services can read too.
    bedrock_secrets_dir: Path = Path("/run/bedrock-secrets")
    # Slack bot and app token, entered with the short-lived service slack-key; only api reads them.
    # Without both tokens, the Slack channel is off.
    slack_secrets_dir: Path = Path("/run/slack-secrets")
    bedrock_connect_timeout_seconds: float = 5.0
    bedrock_read_timeout_seconds: float = 60.0
    # Knowledge base (design values). The files are mounted read-only into api.
    knowledge_files_dir: Path = Path("/srv/knowledge")
    # Off in tests that start the whole app, so no background run touches their data.
    knowledge_sync_enabled: bool = True
    knowledge_sync_minutes_files: float = 5.0
    knowledge_sync_minutes_tickets: float = 5.0
    knowledge_max_file_bytes: int = 5_000_000
    knowledge_chunk_chars: int = 1_200
    knowledge_embed_batch: int = 16
    knowledge_search_limit: int = 5
    # Candidates per search part before both are combined (Reciprocal Rank Fusion).
    knowledge_search_candidates: int = 20
    # A chunk found only by meaning, not by words, counts up to this cosine distance.
    knowledge_max_distance: float = 0.6

    # Sandbox runner (decision 0036): shared job folder and how long to wait for a result. The
    # runner restarts after every job, so the wait includes Docker's restart delay.
    sandbox_jobs_dir: Path = Path("/sandbox-jobs")
    sandbox_timeout_seconds: float = 120.0

    # Chat (design values): earlier messages a new run sees, and their total length.
    chat_history_messages: int = 10
    chat_history_chars: int = 8_000
    # How often the API looks for new states of the cases of all conversations.
    chat_follow_seconds: float = 1.0

    @field_validator("agent_daily_cost_limit_usd", mode="before")
    @classmethod
    def _empty_means_no_limit(cls, value: object) -> object:
        """Compose passes an unset variable as an empty text."""
        return None if value == "" else value

    def read_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<app_secrets_dir>/<name>`."""
        return _read_secret_file(self.app_secrets_dir, name)

    def read_bedrock_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<bedrock_secrets_dir>/<name>`."""
        return _read_secret_file(self.bedrock_secrets_dir, name)

    def read_slack_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<slack_secrets_dir>/<name>`."""
        return _read_secret_file(self.slack_secrets_dir, name)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
