"""Request and response models of the HTTP API."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.approvals.interface import ApprovalStatus, DecisionKind, Outcome, Resolution
from app.audit.interface import Actor
from app.workflows.interface import MAX_REQUEST_LENGTH, CaseStatus

StageName = Literal["anonymous", "totp_required", "totp_setup_required", "authenticated"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(_Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class PasswordChangeRequest(_Strict):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class TotpCodeRequest(_Strict):
    code: str = Field(min_length=6, max_length=12)


class TotpSetupRequest(_Strict):
    # From python -m app.auth.cli create-user, reset-second-factor or setup-code (milestone 9).
    setup_code: str = Field(min_length=1, max_length=128)


class SecondFactorRequest(_Strict):
    code: str | None = Field(default=None, min_length=6, max_length=12)
    recovery_code: str | None = Field(default=None, min_length=16, max_length=32)

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.code is None) == (self.recovery_code is None):
            msg = "Entweder code oder recovery_code angeben."
            raise ValueError(msg)
        return self


class StageResponse(BaseModel):
    stage: StageName


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    roles: list[str]
    areas: list[str]


class SessionResponse(BaseModel):
    stage: StageName
    csrf_token: str | None = None
    user: UserResponse | None = None


class TotpSetupResponse(BaseModel):
    otpauth_uri: str
    secret: str
    qr_svg_data_uri: str


class RecoveryCodesResponse(BaseModel):
    stage: StageName = "authenticated"
    recovery_codes: list[str]


class CaseCreateRequest(_Strict):
    # Chosen by the client, so sending the request twice creates only one case.
    request_id: uuid.UUID
    text: str = Field(min_length=1, max_length=MAX_REQUEST_LENGTH)
    # The chosen model from GET /api/models (decision 0054); None: the task's model.
    model: str | None = Field(default=None, max_length=128)


class DecisionRequest(_Strict):
    """Who decides comes only from the session; unknown fields are rejected."""

    kind: DecisionKind
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    args: dict[str, Any] | None = None


class ResolutionCreateRequest(_Strict):
    resolution: Resolution
    reason: str = Field(min_length=1, max_length=2_000)
    external_id: str | None = Field(default=None, max_length=64)


class AssigneeResponse(BaseModel):
    name: str
    id: str


class TicketOptionsResponse(BaseModel):
    """What the change forms may offer: the configured system and the people to assign to.

    `assignees` belong to the configured system; `assignees_by_system` has one list per ticket
    system, for approvals that keep another one (08.12.2026)."""

    ticket_system: str
    assignees: list[AssigneeResponse]
    assignees_by_system: dict[str, list[AssigneeResponse]]
    # The configured mailbox (decision 0060): the e2e tests refuse to run with a real one.
    mail_system: str


class ExecutionResponse(BaseModel):
    started_at: datetime
    deadline_at: datetime
    outcome: Outcome | None
    outcome_code: str | None
    external_id: str | None
    finished_at: datetime | None
    resolution: Resolution | None
    resolution_reason: str | None
    resolved_by: str | None
    resolved_at: datetime | None
    late_outcome: Outcome | None
    late_external_id: str | None


class ApprovalResponse(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    action: str
    action_version: int
    system: str
    proposed_args: dict[str, Any]
    approved_args: dict[str, Any] | None
    fingerprint: str
    reason: str
    status: ApprovalStatus
    requested_by: str
    created_at: datetime
    expires_at: datetime
    decided_by: str | None
    decided_at: datetime | None
    execute_until: datetime | None
    execution: ExecutionResponse | None
    can_decide: bool


class CaseResponse(BaseModel):
    id: uuid.UUID
    title: str
    status: CaseStatus
    code: str | None
    requested_by: str
    model: str | None
    created_at: datetime
    closed_at: datetime | None
    # support, triage or invoice.
    task: str


class EventResponse(BaseModel):
    id: uuid.UUID
    kind: str
    actor: Actor
    actor_name: str | None
    code: str | None
    tool: str | None
    model: str | None
    duration_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    # Estimate in USD; null means unknown.
    cost_usd: Decimal | None
    created_at: datetime


class SourceResponse(BaseModel):
    """A knowledge source the answer cites; the reader was allowed to see it."""

    label: str
    source: str
    external_id: str
    title: str
    heading: str


class CaseDetailResponse(CaseResponse):
    request_text: str
    answer_text: str | None
    answer_sources: list[SourceResponse]
    approvals: list[ApprovalResponse]
    events: list[EventResponse]


class MessageCreateRequest(_Strict):
    # Chosen by the client, so sending the message twice adds it only once.
    request_id: uuid.UUID
    text: str = Field(min_length=1, max_length=MAX_REQUEST_LENGTH)
    # The chosen model from GET /api/models (decision 0054); None: the task's model. It stays
    # with the conversation.
    model: str | None = Field(default=None, max_length=128)


class MessageSourceResponse(BaseModel):
    label: str
    title: str
    heading: str
    source: str
    # For the link to the knowledge page; None in messages from before decision 0048.
    external_id: str | None


class MessageResponse(BaseModel):
    id: uuid.UUID
    role: Literal["user", "agent"]
    # user: request; agent: notice, answer, proposal, result, handover or error.
    kind: str
    text: str
    sources: list[MessageSourceResponse]
    case_id: uuid.UUID | None
    approval_id: uuid.UUID | None
    created_at: datetime
    # The model that wrote an answer, a proposal or a hand-over of the agent; otherwise None.
    model: str | None


class ConversationSummaryResponse(BaseModel):
    """`busy`: the agent still works on the last message. `waiting_approval`: an approval to a
    message of this conversation still waits for a person (decision 0051)."""

    id: uuid.UUID
    channel: Literal["web", "slack", "phone"]
    title: str
    created_at: datetime
    updated_at: datetime
    busy: bool
    waiting_approval: bool


class ConversationResponse(ConversationSummaryResponse):
    messages: list[MessageResponse]
    # The model chosen for the next message; None: the task's model.
    model: str | None


class ModelChoiceResponse(BaseModel):
    id: str
    label: str


class ModelsResponse(BaseModel):
    """The models a person may choose in the chat and for test requests (decision 0054).

    `choices` is empty without real models; `defaults` names the model of each task."""

    choices: list[ModelChoiceResponse]
    defaults: dict[Literal["triage", "support"], ModelChoiceResponse]


class SlackLinkResponse(BaseModel):
    """`enabled`: Slack is set up; `linked`: the Slack account of this person is linked."""

    enabled: bool
    linked: bool
    linked_at: datetime | None


class LinkCodeResponse(BaseModel):
    code: str
    expires_at: datetime


class AccountResponse(BaseModel):
    number: str
    name: str


class InvoiceOptionsResponse(BaseModel):
    """The expense accounts a booking may use. The server checks every decision again."""

    accounts: list[AccountResponse]


class IssueResponse(BaseModel):
    code: str
    text: str


class InvoiceResponse(BaseModel):
    """An incoming invoice. File content is never sent; values read from it are data."""

    case: CaseResponse
    source: Literal["upload", "mail"]
    file_name: str
    media_type: str
    size: int
    sha256: str
    mail_sender: str | None
    read: str | None
    read_reason: str | None
    # xml, zugferd or model; values from a model are unchecked.
    fields_source: str | None
    fields: dict[str, Any] | None
    supplier: dict[str, Any] | None
    order_total: str | None
    issues: list[IssueResponse]
    proposal: str | None
    query_case_id: uuid.UUID | None


# ----- dashboard (decision 0040) -------------------------------------------------------


class CaseCountResponse(BaseModel):
    task: str
    status: CaseStatus
    count: int


class ProblemResponse(BaseModel):
    kind: str
    code: str | None
    count: int


class DayCostResponse(BaseModel):
    """Model costs of the day (UTC) in all areas; `estimated_usd` is None if not estimable."""

    estimated_usd: Decimal | None
    limit_usd: Decimal | None
    mode: Literal["disabled", "scripted", "live"]
    # Euro for one US dollar (11.12.2026); None without a rate. `eur_per_usd_since`: when an admin
    # set it, None for the start value of the configuration.
    eur_per_usd: Decimal | None
    eur_per_usd_since: datetime | None


class OverviewResponse(BaseModel):
    cases: list[CaseCountResponse]
    open_approvals: int
    problems: list[ProblemResponse]
    problem_hours: int
    # Only for management.
    costs: DayCostResponse | None


class TileModel(_Strict):
    id: str = Field(max_length=32)
    x: int
    y: int
    w: int
    h: int


class LayoutRequest(_Strict):
    tiles: list[TileModel] = Field(max_length=20)


class CurrencyRequest(_Strict):
    currency: Literal["USD", "EUR"]


class LayoutResponse(BaseModel):
    # The currency this person chose for the model costs (11.12.2026).
    currency: Literal["USD", "EUR"]
    tiles: list[TileModel]
    # The tiles this person may add; the server shows no data outside the own rights anyway.
    allowed: list[str]
    source: Literal["own", "role", "built_in"]
    may_manage: bool


class RoleDefaultRequest(_Strict):
    tiles: list[TileModel] = Field(max_length=20)
    allowed: list[str] = Field(max_length=20)


class RoleDefaultResponse(BaseModel):
    role: str
    tiles: list[TileModel]
    allowed: list[str]
    changed: bool


class DayResponse(BaseModel):
    day: date
    cases_created: int
    cases_completed: int
    approved: int
    rejected: int
    lapsed: int
    errors: int
    # Only for management, like the costs of the overview.
    costs_usd: Decimal | None


class ModelUsageResponse(BaseModel):
    """Calls of one model in the period; costs of the priced calls only."""

    model: str
    calls: int
    failed_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    unpriced_calls: int
    median_ms: int | None


class TaskCostResponse(BaseModel):
    """Model costs per task; `task` is "deleted" for cases that no longer exist."""

    task: str
    cases: int
    cost_usd: Decimal
    unpriced_calls: int


class ApprovalBalanceResponse(BaseModel):
    """How approvals in the own areas were decided in the period."""

    days: int
    approved: int
    rejected: int
    lapsed: int
    median_minutes: float | None


class SourceStatusResponse(BaseModel):
    source: str
    last_run_at: datetime | None
    last_success_at: datetime | None
    code: str | None
    documents: int
    updated: int | None
    deleted: int | None
    failed: int | None


class PipelineResponse(BaseModel):
    system: str
    direction: Literal["read", "write"]
    last_run_at: datetime
    code: str
    duration_ms: int
    last_ok_at: datetime | None
    last_error_at: datetime | None
    last_error_code: str | None
    failures: int
    failures_since: datetime | None


# ----- connected systems (decision 0053) ------------------------------------------------


class TemplateFieldResponse(BaseModel):
    name: str
    label: str
    secret: bool


class SiteOptionResponse(BaseModel):
    site: str
    label: str


class TemplateResponse(BaseModel):
    """A system that can be connected. `unavailable` says why it is not offered now."""

    system: str
    label: str
    site_label: str
    site_hint: str
    fields: list[TemplateFieldResponse]
    unavailable: str | None
    may_connect: bool
    # Connected through the provider's sign-in instead of the form (Gmail, decision 0060).
    oauth: bool = False
    # The sites to choose from instead of typing one (IMAP, decision 0061).
    site_options: list[SiteOptionResponse] = Field(default_factory=list)


class GoogleStartRequest(BaseModel):
    """Gmail's sign-in (decision 0060); `site` only for the tests' mock."""

    model_config = ConfigDict(extra="forbid")

    site: str | None = Field(default=None, max_length=200)


class GoogleFinishRequest(BaseModel):
    """What Google sent back to the callback, passed on by the page Pipelines (decision 0060)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=512)


class GoogleLinkResponse(BaseModel):
    """Where the browser goes for Google's sign-in (decision 0060)."""

    url: str


class ConnectionRequest(_Strict):
    """The values of the form, credentials included: passed once to n8n, never stored."""

    system: str = Field(min_length=1, max_length=32)
    site: str = Field(min_length=1, max_length=200)
    values: dict[str, str] = Field(max_length=10)


class ConnectionResponse(BaseModel):
    system: str
    site: str
    status: Literal["connected", "failed", "disconnected"]
    code: str | None
    changed_at: datetime


# ----- benchmark (decision 0041) -------------------------------------------------------


class BenchmarkRunResponse(BaseModel):
    id: uuid.UUID
    test_set: Literal["wissen", "werkzeuge", "rechnungen", "telefon"]
    model: str
    task: str
    prompt_version: str
    judge_model: str | None
    status: Literal["running", "completed", "cost_limit", "failed"]
    code: str | None
    started_at: datetime
    finished_at: datetime | None
    cases_total: int
    cases_done: int
    max_usd: Decimal | None
    eur_per_usd: Decimal | None
    quality_pct: Decimal | None
    tool_success_pct: Decimal | None
    latency_p50_ms: int | None
    latency_p95_ms: int | None
    cost_per_case_eur: Decimal | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    judge_cost_usd: Decimal | None


class BenchmarkResultResponse(BaseModel):
    case_id: str
    ok: bool
    score: Decimal
    outcome: str
    code: str
    detail: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    # The answer to a fictional test question, for the sample by hand.
    answer: str | None


class BenchmarkRunDetailResponse(BenchmarkRunResponse):
    results: list[BenchmarkResultResponse]


# ----- operating settings (decisions 0034, 0046) -------------------------------------------

# Long enough for a list of people to assign to; the checks of the value come after.
_MAX_CONFIG_VALUE: Final = 2_000


class ConfigEntryResponse(BaseModel):
    """One value as text, as in `.env`. `start_value` is None where there is none to go back to."""

    key: str
    value: str
    start_value: str | None
    changed: bool
    changed_at: datetime | None
    changed_by_name: str | None


class ConfigInfoResponse(BaseModel):
    """Only shown: changing them needs a restart and the checks at the start."""

    model_mode: str
    region: str
    # Google Vertex AI (decision 0062): the project, and the only allowed location.
    vertex_project: str
    vertex_location: str
    # The model each task uses in the current mode ("scripted" for the test model), and its name.
    models: dict[str, str]
    model_labels: dict[str, str]


class ConfigResponse(BaseModel):
    entries: list[ConfigEntryResponse]
    info: ConfigInfoResponse
    # Pending and approved, not yet executed approvals per system they write to (decisions 0030,
    # 0055): ticket systems, accounting systems and mailboxes.
    open_approvals: dict[str, int]
    # The ticket systems that are set up now and may be chosen (decisions 0030, 0053).
    usable_ticket_systems: list[str]
    # Every system that is set up now, of all kinds (decision 0055).
    usable_systems: list[str]


class ConfigChangeRequest(_Strict):
    value: str = Field(max_length=_MAX_CONFIG_VALUE)
    # The value the page showed; another one means someone changed it meanwhile.
    expected: str = Field(max_length=_MAX_CONFIG_VALUE)


class ConfigResetRequest(_Strict):
    expected: str = Field(max_length=_MAX_CONFIG_VALUE)


class ConfigChangeResponse(BaseModel):
    id: uuid.UUID
    key: str
    action: str
    old_value: str
    new_value: str
    changed_at: datetime
    changed_by_name: str | None


# ----- knowledge page (decision 0047) -------------------------------------------------------

# Hard caps of the request; the knowledge module checks the configured limits after that.
_MAX_ARTICLE_TITLE: Final = 300
_MAX_ARTICLE_TEXT: Final = 100_000
_MAX_TAGS: Final = 10


class AccessResponse(BaseModel):
    public: bool
    roles: list[str]
    areas: list[str]


class KnowledgeDocumentResponse(BaseModel):
    source: str
    external_id: str
    title: str
    access: AccessResponse
    synced_at: datetime
    # Only articles can be changed, and only by those decision 0047 allows.
    editable: bool


class KnowledgeOverviewResponse(BaseModel):
    public: int
    support: int
    finance: int
    management_only: int
    total: int


class KnowledgeListResponse(BaseModel):
    overview: KnowledgeOverviewResponse
    documents: list[KnowledgeDocumentResponse]
    may_create: bool


class KnowledgeSectionResponse(BaseModel):
    heading: str
    content: str


class ArticleChangeResponse(BaseModel):
    version: int
    action: str
    title: str
    text: str
    access: AccessResponse
    changed_at: datetime
    changed_by_name: str | None


class ArticleResponse(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    text: str
    access: AccessResponse
    version: int
    updated_at: datetime
    updated_by_name: str | None
    may_edit_text: bool
    may_manage: bool
    history: list[ArticleChangeResponse]


class KnowledgeDocumentDetailResponse(BaseModel):
    document: KnowledgeDocumentResponse
    sections: list[KnowledgeSectionResponse]
    article: ArticleResponse | None


class ArticleCreateRequest(_Strict):
    title: str = Field(max_length=_MAX_ARTICLE_TITLE)
    text: str = Field(max_length=_MAX_ARTICLE_TEXT)
    public: bool
    roles: list[str] = Field(max_length=_MAX_TAGS)
    areas: list[str] = Field(max_length=_MAX_TAGS)
    # A mail template (decision 0060); chosen once, when the article is created.
    kind: Literal["article", "mail_template"] = "article"


class ArticleEditRequest(_Strict):
    title: str = Field(max_length=_MAX_ARTICLE_TITLE)
    text: str = Field(max_length=_MAX_ARTICLE_TEXT)
    # The version the page showed; another one means someone saved meanwhile.
    expected_version: int = Field(ge=1)


class ArticleAccessRequest(_Strict):
    public: bool
    roles: list[str] = Field(max_length=_MAX_TAGS)
    areas: list[str] = Field(max_length=_MAX_TAGS)
    expected_version: int = Field(ge=1)


class ArticleRevertRequest(_Strict):
    version: int = Field(ge=1)
    expected_version: int = Field(ge=1)


class ArticleArchiveRequest(_Strict):
    expected_version: int = Field(ge=1)


# ----- the page Mail (decision 0060) --------------------------------------------------------

_MailAddress = Annotated[str, Field(pattern=r"^[^@\s,;<>]{1,64}@[^@\s,;<>]{1,189}$")]


class MailEntryResponse(BaseModel):
    source: str
    external_id: str
    subject: str
    sender: str
    recipients: list[str]
    cc: list[str]
    received: str
    thread: str
    text: str
    # No proposal: the sender had reached the daily limit that day (decision 0064).
    sender_limit_reached: bool = False


class MailTemplateResponse(BaseModel):
    id: uuid.UUID
    title: str
    text: str


class MailNewRequest(_Strict):
    """A new mail from the form; the rules of `send_mail` check it again."""

    recipients: list[_MailAddress] = Field(min_length=1, max_length=20)
    cc: list[_MailAddress] = Field(default_factory=list, max_length=20)
    subject: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=20_000)


class MailDraftRequest(_Strict):
    """A new mail the agent writes: to whom, and what it is about."""

    recipients: list[_MailAddress] = Field(default_factory=list, max_length=20)
    wish: str = Field(min_length=1, max_length=2_000)


# ----- contacts (decision 0063) -------------------------------------------------------------

ContactLevelName = Literal["blocked", "public", "own"]


class ContactCreateRequest(_Strict):
    # An address or a domain; the contacts module checks and normalizes it.
    pattern: str = Field(min_length=1, max_length=254)
    level: ContactLevelName
    customer_id: str | None = Field(default=None, max_length=64)


class ContactUpdateRequest(_Strict):
    level: ContactLevelName
    customer_id: str | None = Field(default=None, max_length=64)
    # The version the page showed; another one means someone changed the entry meanwhile.
    version: int = Field(ge=1)


class ContactResponse(BaseModel):
    id: uuid.UUID
    pattern: str
    level: str
    customer_id: str | None
    customer_name: str | None
    version: int
    changed_at: datetime
    changed_by_name: str | None


class ContactChangeResponse(BaseModel):
    id: uuid.UUID
    pattern: str
    action: str
    old_level: str | None
    new_level: str | None
    old_customer_id: str | None
    new_customer_id: str | None
    changed_at: datetime
    changed_by_name: str | None


class ContactsResponse(BaseModel):
    entries: list[ContactResponse]
    history: list[ContactChangeResponse]


class CustomerOptionResponse(BaseModel):
    """A customer of the current CRM to choose for the level `own`."""

    id: str
    name: str
