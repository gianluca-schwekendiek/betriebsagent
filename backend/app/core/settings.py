"""Settings from environment variables; secrets are read from files in the secrets directory."""

import re
from collections.abc import Awaitable, Callable
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# A phone number in E.164 without "+", as sipgate's transfer expects it.
_PHONE_NUMBER = re.compile(r"[0-9]{6,15}")

# The systems of each kind besides tickets (decision 0055): the mock, or a system connected on the
# page Pipelines. The modules take their lists from these types.
CrmSystem = Literal["mock-crm", "hubspot"]
ErpSystem = Literal["mock-erp", "erpnext"]
AccountingSystem = Literal["mock-accounting", "lexware"]
MailSystem = Literal["mock-mail", "gmail", "imap"]

# Before decision 0062 the model settings were named after Bedrock. An old name is read only when
# the new one is missing or empty, so an existing .env keeps working.
_OLD_MODEL_NAMES = {
    "agent_model": "bedrock_model",
    "agent_model_support": "bedrock_model_support",
    "agent_model_triage": "bedrock_model_triage",
    "agent_model_invoice": "bedrock_model_invoice",
    "agent_model_phone": "bedrock_model_phone",
    "agent_model_mail": "bedrock_model_mail",
    "agent_allowed_models": "bedrock_allowed_models",
}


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
    # Owns the schemas and runs the migrations (milestone 9); db_user only reads and writes data.
    # Its password lies in a folder that api does not mount.
    db_owner_user: str = "app_owner"
    owner_secrets_dir: Path = Path("/run/owner-secrets")
    workflow_db_name: str = "business_agent_dbos"
    workflow_db_pool_size: int = 5
    session_idle_minutes: int = 30
    session_absolute_hours: int = 8
    pre_auth_minutes: int = 10
    # Wrong passwords for one account from one address, and wrong second factors of an account.
    login_max_failures: int = 5
    # Wrong passwords for one account from all addresses together (decision 0044).
    login_account_max_failures: int = 50
    login_lock_minutes: int = 15
    # Limit per client address (milestone 9, design values): failed passwords and codes that are
    # free, the longest wait after more, and when an address without new failures is forgotten.
    login_ip_free_failures: int = 10
    login_ip_max_wait_seconds: int = 900
    login_ip_forget_minutes: int = 60
    # How long a code for setting up the second factor stays valid (milestone 9, design value).
    totp_setup_code_hours: int = 72
    n8n_base_url: str = "http://n8n:5678"
    connector_timeout_seconds: float = 30.0
    # Connecting systems from the page Pipelines (decision 0053): the helper service with the n8n
    # CLI, the folder of the templates, and how long a new pipeline may take to answer.
    n8n_connect_url: str = "http://n8n-connect:5679"
    pipelines_dir: Path = Path("pipelines")
    connect_wait_seconds: float = 40.0
    # Set when Jira is connected through .env (pipelines/jira/README.md); only read to refuse a
    # second connection. Never contains a credential.
    jira_site_url: str = ""
    # The one ticket system that ticket actions write to and the agent reads tickets from.
    ticket_system: Literal["mock-tickets", "jira", "zammad"] = "mock-tickets"
    # People tickets may be assigned to, one list per ticket system (08.12.2026): comma-separated
    # `name=id` pairs. `ticket_assignees` is the list of mock-tickets; empty means the mock team
    # there and nobody for Jira and Zammad. Zammad IDs are numbers.
    ticket_assignees: str = ""
    ticket_assignees_jira: str = ""
    ticket_assignees_zammad: str = ""
    # Incoming invoices (milestone 6): expense accounts as number=name pairs; empty: the accounts
    # of the test company. Tolerance against the purchase order, and the payment term used when an
    # invoice names no due date.
    invoice_accounts: str = ""
    # Lexware Office books on posting categories, not on account numbers (decision 0055):
    # comma-separated `number=category ID` pairs; only mapped accounts can be booked there.
    invoice_accounts_lexware: str = ""
    # The system of each other kind (decision 0055); an admin may pick one that is set up.
    crm_system: CrmSystem = "mock-crm"
    erp_system: ErpSystem = "mock-erp"
    accounting_system: AccountingSystem = "mock-accounting"
    mail_system: MailSystem = "mock-mail"
    invoice_po_tolerance_percent: Decimal = Decimal(2)
    invoice_payment_days: int = 30
    # How often the API reads the agent's mailbox.
    mailbox_poll_seconds: float = 60.0
    # Decision 0060: from a mailbox with labels (Gmail), invoices only from mails with this one;
    # over IMAP, the folder of this name (decision 0061).
    mailbox_invoice_label: str = "Rechnungen"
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
    # live: real models from AWS Bedrock and Google Vertex AI (decision 0062); "bedrock", the name
    # before, means the same.
    agent_model_mode: Literal["disabled", "scripted", "live"] = "disabled"
    # Limits per agent run: model requests, tool calls and output tokens per response.
    agent_request_limit: int = 6
    agent_tool_call_limit: int = 10
    agent_max_output_tokens: int = 2_000
    # Estimated model costs per day (UTC) in USD. Required in live mode: the API does not start
    # without it. Reached: no further model call that day, a person takes over.
    agent_daily_cost_limit_usd: Decimal | None = None
    # Limits per day from midnight German time (decision 0064); None (empty in .env): no limit.
    # Cases with a model of one person; answer proposals and invoices from the mails of one sender;
    # calls with consent from one number; uploaded invoices and saved article versions of a person.
    agent_requests_per_person_day: int | None = Field(default=100, ge=1)
    agent_requests_per_sender_day: int | None = Field(default=10, ge=1)
    phone_calls_per_number_day: int | None = Field(default=5, ge=1)
    invoice_uploads_per_person_day: int | None = Field(default=100, ge=1)
    article_versions_per_person_day: int | None = Field(default=500, ge=1)
    # Model runs at the same time in the API; more wait for a free place (decision 0064).
    agent_parallel_runs: int = Field(default=4, ge=1)
    # Price per million tokens for calls without an estimate; default: Haiku 4.5 in the EU profile
    # as measured on 02.12.2026 (docs/STATUS.md).
    # Euro for one US dollar, to show the model costs in euro on the start page (11.12.2026);
    # an admin keeps it current on the settings page. None: costs only in USD.
    eur_per_usd: Decimal | None = Field(default=None, gt=0)
    agent_fallback_input_usd_per_mtok: Decimal = Decimal("1.10")
    agent_fallback_output_usd_per_mtok: Decimal = Decimal("5.50")
    bedrock_region: str = "eu-central-1"
    # How the API signs in at AWS: the Bedrock API key (local, docs/BEDROCK.md) or IAM Roles
    # Anywhere with the server's certificate (decision 0045): the AWS profile "bedrock" in
    # AWS_CONFIG_FILE, written by the tool aws-identity.
    bedrock_auth: Literal["api_key", "roles_anywhere"] = "api_key"
    # Model for every task without its own entry: a Bedrock model ID, or a Claude model on Vertex
    # AI as vertex:eu:<model> (decision 0062).
    agent_model: str = "eu.anthropic.claude-haiku-5-5"
    # Model per task; empty means agent_model.
    agent_model_support: str = ""
    agent_model_triage: str = ""
    agent_model_invoice: str = ""
    agent_model_phone: str = ""
    agent_model_mail: str = ""
    # Comma-separated models that tasks may use: EU inference profiles or models in Frankfurt on
    # Bedrock (decision 0052), the location eu on Vertex AI (decision 0062); empty means the tested
    # default list in app.agent.providers.
    agent_allowed_models: str = ""
    # The old names of the seven settings above (_OLD_MODEL_NAMES); only read when the new one is
    # missing or empty.
    bedrock_model: str = ""
    bedrock_model_support: str = ""
    bedrock_model_triage: str = ""
    bedrock_model_invoice: str = ""
    bedrock_model_phone: str = ""
    bedrock_model_mail: str = ""
    bedrock_allowed_models: str = ""
    # Comma-separated models the benchmark may call, with the same EU rule (decisions 0041, 0052,
    # 0062); they need not be in agent_allowed_models, because the benchmark is how a model gets
    # there.
    benchmark_models: str = ""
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
    # Google Vertex AI (decision 0062): the project that pays for the Claude models. Needed as soon
    # as a model vertex:... is allowed.
    vertex_project: str = ""
    # How the API signs in at Google: a credentials file (local: your Google account from
    # vertex-login, or the key of a service account from vertex-key; docs/VERTEX.md), or Workload
    # Identity Federation with the server's certificate (decision 0062).
    vertex_auth: Literal["credentials_file", "workload_identity"] = "credentials_file"
    # Only api reads it, like bedrock_secrets_dir.
    vertex_secrets_dir: Path = Path("/run/vertex-secrets")
    vertex_connect_timeout_seconds: float = 5.0
    vertex_read_timeout_seconds: float = 60.0
    # Knowledge base (design values). The files are mounted read-only into api.
    knowledge_files_dir: Path = Path("/srv/knowledge")
    # Off in tests that start the whole app, so no background run touches their data.
    knowledge_sync_enabled: bool = True
    knowledge_sync_minutes_files: float = 5.0
    knowledge_sync_minutes_tickets: float = 5.0
    knowledge_sync_minutes_mails: float = 5.0
    # Articles are indexed right after saving (decision 0047); the run adds their vectors.
    knowledge_sync_minutes_articles: float = 5.0
    knowledge_article_max_chars: int = 50_000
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

    # Phone over sipgate Flow (milestone 7, decision 0038). The webhook's shared secret lies in its
    # own folder, entered with the short-lived service sipgate-key; without it, the endpoint is off.
    phone_secrets_dir: Path = Path("/run/sipgate-secrets")
    # Spoken in the announcement: whom the caller reached and where the privacy notice is.
    phone_company_name: str = "Beispiel GmbH"
    phone_privacy_reference: str = "Hinweise zum Datenschutz finden Sie auf unserer Website."
    # Handover: the number in E.164 without "+", and the caller ID shown there; sipgate needs all
    # three. Without a number, the caller hears where to get help and the call ends.
    phone_transfer_number: str = ""
    phone_caller_id_name: str = ""
    phone_caller_id_number: str = ""
    # Voice services hosted by sipgate (decision 0038). Voice and language belong to the provider.
    phone_tts_provider: Literal["kugelaudio", "azure", "eleven_labs"] = "kugelaudio"
    phone_tts_voice: str = "963"
    phone_tts_language: str = "de"
    phone_stt_provider: Literal[
        "SIPGATE_QWEN", "SIPGATE_PARAKEET", "AZURE", "DEEPGRAM", "ELEVEN_LABS"
    ] = "SIPGATE_QWEN"
    phone_stt_language: str = "de-DE"
    # Design values. How long a webhook waits for an answer before the caller hears a hold line
    # (sipgate allows about 5 s), hold lines in a row before a handover, and questions per call.
    phone_wait_seconds: float = Field(default=3.0, gt=0, le=4.0)
    phone_hold_lines_max: int = Field(default=3, ge=1, le=10)
    phone_questions_max: int = Field(default=10, ge=1, le=50)

    @model_validator(mode="before")
    @classmethod
    def _old_model_names(cls, data: object) -> object:
        """An old model setting counts if its new name is missing or empty (_OLD_MODEL_NAMES)."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for new, old in _OLD_MODEL_NAMES.items():
            if str(data.get(new) or "").strip():
                continue
            if str(data.get(old) or "").strip():
                data[new] = data[old]
            else:
                # Compose passes an unset variable as an empty text; then the default applies.
                data.pop(new, None)
        return data

    @field_validator("agent_model_mode", mode="before")
    @classmethod
    def _bedrock_means_live(cls, value: object) -> object:
        """The mode was called "bedrock" before decision 0062."""
        return "live" if value == "bedrock" else value

    @field_validator(
        "agent_daily_cost_limit_usd",
        "eur_per_usd",
        "agent_requests_per_person_day",
        "agent_requests_per_sender_day",
        "phone_calls_per_number_day",
        "invoice_uploads_per_person_day",
        "article_versions_per_person_day",
        mode="before",
    )
    @classmethod
    def _empty_means_no_limit(cls, value: object) -> object:
        """Compose passes an unset variable as an empty text."""
        return None if value == "" else value

    @field_validator(
        "phone_company_name",
        "phone_privacy_reference",
        "phone_tts_provider",
        "phone_tts_voice",
        "phone_tts_language",
        "phone_stt_provider",
        "phone_stt_language",
        mode="before",
    )
    @classmethod
    def _empty_means_default(cls, value: object, info: ValidationInfo) -> object:
        """Compose passes an unset variable as an empty text; then the default applies."""
        if isinstance(value, str) and not value.strip() and info.field_name:
            return cls.model_fields[info.field_name].default
        return value

    @field_validator("phone_transfer_number", "phone_caller_id_number")
    @classmethod
    def _phone_number(cls, value: str) -> str:
        """E.164 without "+": digits only, as sipgate's transfer expects."""
        value = value.strip()
        if value and not _PHONE_NUMBER.fullmatch(value):
            raise ValueError("a phone number needs 6 to 15 digits, without + or spaces")
        return value

    @model_validator(mode="after")
    def _transfer_complete(self) -> Self:
        """sipgate refuses a transfer without the caller ID name and number."""
        if self.phone_transfer_number and not (
            self.phone_caller_id_name.strip() and self.phone_caller_id_number
        ):
            raise ValueError(
                "PHONE_TRANSFER_NUMBER needs PHONE_CALLER_ID_NAME and PHONE_CALLER_ID_NUMBER"
            )
        return self

    def read_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<app_secrets_dir>/<name>`."""
        return _read_secret_file(self.app_secrets_dir, name)

    def read_owner_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<owner_secrets_dir>/<name>`."""
        return _read_secret_file(self.owner_secrets_dir, name)

    def read_bedrock_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<bedrock_secrets_dir>/<name>`."""
        return _read_secret_file(self.bedrock_secrets_dir, name)

    def read_vertex_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<vertex_secrets_dir>/<name>`."""
        return _read_secret_file(self.vertex_secrets_dir, name)

    def read_slack_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<slack_secrets_dir>/<name>`."""
        return _read_secret_file(self.slack_secrets_dir, name)

    def read_phone_secret(self, name: str) -> SecretStr:
        """Read the secret stored in `<phone_secrets_dir>/<name>`."""
        return _read_secret_file(self.phone_secrets_dir, name)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


# The start values with those an admin changed in the interface, read anew at every call
# (decision 0046). The API builds it; a module that needs a current value takes it.
CurrentSettings = Callable[[], Awaitable[Settings]]
