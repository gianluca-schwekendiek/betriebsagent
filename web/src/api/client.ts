export type Stage = 'anonymous' | 'totp_required' | 'totp_setup_required' | 'authenticated'

export interface SessionUser {
  id: string
  email: string
  display_name: string
  roles: string[]
  areas: string[]
}

export interface SessionState {
  stage: Stage
  csrf_token: string | null
  user: SessionUser | null
}

export interface TotpSetup {
  otpauth_uri: string
  secret: string
  qr_svg_data_uri: string
}

export type CaseStatus = 'new' | 'waiting' | 'unclear' | 'completed' | 'needs_human'
export type Outcome = 'executed' | 'not_executed' | 'unknown'
export type Resolution = 'executed' | 'not_executed'

export interface TicketArgs {
  subject: string
  description: string
  category: string
  urgency: 'low' | 'normal' | 'high'
  contact_id: string | null
}

export interface Execution {
  started_at: string
  deadline_at: string
  outcome: Outcome | null
  outcome_code: string | null
  external_id: string | null
  finished_at: string | null
  resolution: Resolution | null
  resolution_reason: string | null
  resolved_by: string | null
  resolved_at: string | null
  late_outcome: Outcome | null
  late_external_id: string | null
}

export type TicketStatus = 'open' | 'in_progress' | 'closed'

export interface CommentArgs {
  ticket_id: string
  text: string
}

export interface StatusArgs {
  ticket_id: string
  status: TicketStatus
}

/** Name and id belong together: the server checks both against its list. */
export interface AssignArgs {
  ticket_id: string
  assignee_name: string
  assignee_id: string
}

export interface BookingLine {
  description: string
  quantity: string
  unit_price: string
  tax_rate: string
}

/** Book an incoming invoice and file its original (milestone 6). Only the account may change. */
export interface BookInvoiceArgs {
  invoice_id: string
  supplier_id: string
  supplier_name: string
  invoice_number: string
  invoice_date: string
  due_date: string
  order_reference: string | null
  currency: 'EUR'
  net_total: string
  tax_total: string
  gross_total: string
  account: string
  account_name: string
  lines: BookingLine[]
  file_name: string
  file_sha256: string
}

/** A query to the supplier as a draft in the agent's mailbox; it is not sent. */
export interface DraftQueryArgs {
  invoice_id: string
  recipient: string
  subject: string
  text: string
}

/** A mail of the agent (decision 0060); it goes out only with the approval. */
export interface SendMailArgs {
  recipients: string[]
  cc: string[]
  subject: string
  text: string
  /** The message of the mailbox it answers; that conversation stays as proposed. */
  in_reply_to: string | null
}

interface ActionOf<A extends string, T> {
  action: A
  proposed_args: T
  approved_args: T | null
}

export type ApprovalAction =
  | ActionOf<'create_ticket', TicketArgs>
  | ActionOf<'comment_ticket', CommentArgs>
  | ActionOf<'set_ticket_status', StatusArgs>
  | ActionOf<'assign_ticket', AssignArgs>
  | ActionOf<'book_invoice', BookInvoiceArgs>
  | ActionOf<'draft_query', DraftQueryArgs>
  | ActionOf<'send_mail', SendMailArgs>
export type ActionName = ApprovalAction['action']
export type ActionArgs = ApprovalAction['proposed_args']

export interface ApprovalCommon {
  id: string
  case_id: string
  action_version: number
  system: string
  fingerprint: string
  reason: string
  status: 'pending' | 'approved' | 'rejected' | 'expired' | 'cancelled'
  requested_by: string
  created_at: string
  expires_at: string
  decided_by: string | null
  decided_at: string | null
  execute_until: string | null
  execution: Execution | null
  can_decide: boolean
}

export type Approval = ApprovalCommon & ApprovalAction

export interface TicketOptions {
  ticket_system: string
  /** The people of the configured system. */
  assignees: { name: string; id: string }[]
  /** One list per ticket system, for approvals that keep another one (08.12.2026). */
  assignees_by_system: Record<string, { name: string; id: string }[]>
}

export interface InvoiceOptions {
  accounts: { number: string; name: string }[]
}

/** The fingerprint identifies the proposal the user saw; the server refuses any other one. */
export type Decision =
  | { kind: 'approve' | 'reject'; fingerprint: string }
  | { kind: 'change'; fingerprint: string; args: ActionArgs }

export interface ResolutionInput {
  resolution: Resolution
  reason: string
  external_id: string | null
}

export interface CaseSummary {
  id: string
  title: string
  status: CaseStatus
  code: string | null
  requested_by: string
  model: string | null
  created_at: string
  closed_at: string | null
  /** support, triage or invoice */
  task: string
}

export interface CaseEvent {
  id: string
  kind: string
  actor: 'user' | 'agent' | 'system'
  actor_name: string | null
  code: string | null
  tool: string | null
  model: string | null
  duration_ms: number | null
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: string | null
  created_at: string
}

export interface AnswerSource {
  label: string
  source: string
  external_id: string
  title: string
  heading: string
}

export interface CaseDetail extends CaseSummary {
  request_text: string
  answer_text: string | null
  answer_sources: AnswerSource[]
  approvals: Approval[]
  events: CaseEvent[]
}

export interface ChatSource {
  label: string
  title: string
  heading: string
  source: string
  /** For the link to the knowledge page; null in messages from before decision 0048. */
  external_id: string | null
}

/** user: request; agent: notice, answer, proposal, result, handover or error. */
export interface ChatMessage {
  id: string
  role: 'user' | 'agent'
  kind: string
  text: string
  sources: ChatSource[]
  case_id: string | null
  approval_id: string | null
  created_at: string
  /** The model that wrote an answer, a proposal or a hand-over of the AI; otherwise null. */
  model: string | null
}

/** busy: the AI still works on the last message; the next one has to wait. waiting_approval: an
 * approval to a message of this chat is still open. */
export interface ConversationSummary {
  id: string
  channel: 'web' | 'slack' | 'phone'
  title: string
  created_at: string
  updated_at: string
  busy: boolean
  waiting_approval: boolean
}

export interface Conversation extends ConversationSummary {
  messages: ChatMessage[]
  /** The model chosen for the next message (decision 0054); null: the model of the task. */
  model: string | null
}

export interface ModelChoice {
  id: string
  label: string
}

/** The models a person may choose (decision 0054); none without real models. */
export interface Models {
  choices: ModelChoice[]
  defaults: { triage: ModelChoice; support: ModelChoice }
}

/** enabled: Slack is set up; linked: the Slack account of this person is linked. */
export interface SlackLink {
  enabled: boolean
  linked: boolean
  linked_at: string | null
}

export interface LinkCode {
  code: string
  expires_at: string
}

/** An incoming invoice. Values read from the file come from outside; `fields_source` model means
 * a model read them and nobody has checked them yet. */
export interface Invoice {
  case: CaseSummary
  source: 'upload' | 'mail'
  file_name: string
  media_type: string
  size: number
  sha256: string
  mail_sender: string | null
  read: string | null
  read_reason: string | null
  fields_source: 'xml' | 'zugferd' | 'model' | null
  fields: InvoiceFields | null
  supplier: { id: string; name: string; default_account: string | null } | null
  order_total: string | null
  issues: { code: string; text: string }[]
  proposal: 'book' | 'query' | null
  query_case_id: string | null
}

export interface InvoiceFields {
  number: string | null
  issue_date: string | null
  due_date: string | null
  service_date: string | null
  currency: string | null
  order_reference: string | null
  seller: {
    name: string | null
    vat_id: string | null
    tax_number: string | null
    street: string | null
    postal_code: string | null
    city: string | null
    email: string | null
  }
  net_total: string | null
  tax_total: string | null
  gross_total: string | null
  tax_rates: string[]
  lines: { description: string | null; quantity: string | null; unit_price: string | null; net: string | null }[]
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

let csrfToken: string | null = null

export function setCsrfToken(token: string | null): void {
  csrfToken = token
}

/** Dashboard (decision 0040): only counts, times and codes, never content. */
export interface CaseCount {
  task: string
  status: CaseStatus
  count: number
}

export interface Problem {
  kind: string
  code: string | null
  count: number
}

export interface DayCosts {
  /** null: some calls have neither a price nor tokens */
  estimated_usd: string | null
  limit_usd: string | null
  mode: 'disabled' | 'scripted' | 'live'
  /** Euro for one US dollar; null without a rate. */
  eur_per_usd: string | null
  /** When an admin set the rate; null for the start value. */
  eur_per_usd_since: string | null
}

export type Currency = 'USD' | 'EUR'

export interface ModelUsage {
  model: string
  calls: number
  failed_calls: number
  input_tokens: number
  output_tokens: number
  cost_usd: string
  unpriced_calls: number
  median_ms: number | null
}

export interface TaskCost {
  /** "deleted" for cases that no longer exist */
  task: string
  cases: number
  cost_usd: string
  unpriced_calls: number
}

export interface ApprovalBalance {
  days: number
  approved: number
  rejected: number
  lapsed: number
  median_minutes: number | null
}

export interface Overview {
  cases: CaseCount[]
  open_approvals: number
  problems: Problem[]
  problem_hours: number
  /** Only for management. */
  costs: DayCosts | null
}

export interface SourceStatus {
  source: string
  last_run_at: string | null
  last_success_at: string | null
  code: string | null
  documents: number
  updated: number | null
  deleted: number | null
  failed: number | null
}

export interface PipelineStatus {
  system: string
  direction: 'read' | 'write'
  last_run_at: string
  code: string
  duration_ms: number
  last_ok_at: string | null
  last_error_at: string | null
  last_error_code: string | null
  failures: number
  failures_since: string | null
}

/** A system an admin may connect on the page Pipelines (decision 0053). */
export interface ConnectionTemplate {
  system: string
  label: string
  site_label: string
  site_hint: string
  fields: { name: string; label: string; secret: boolean }[]
  /** Why it is not offered now; null if it is. */
  unavailable: string | null
  may_connect: boolean
  /** Connected through the provider's sign-in instead of the form (Gmail, decision 0060). */
  oauth: boolean
  /** The sites to choose from instead of typing one (IMAP, decision 0061). */
  site_options: { site: string; label: string }[]
}

export interface Connection {
  system: string
  site: string
  status: 'connected' | 'failed' | 'disconnected'
  code: string | null
  changed_at: string
}

/** Benchmark (decision 0041): runs of the test sets, started on the command line. */
export type TestSet = 'wissen' | 'werkzeuge' | 'rechnungen' | 'telefon'

export interface BenchmarkRun {
  id: string
  test_set: TestSet
  model: string
  task: string
  prompt_version: string
  judge_model: string | null
  status: 'running' | 'completed' | 'cost_limit' | 'failed'
  code: string | null
  started_at: string
  finished_at: string | null
  cases_total: number
  cases_done: number
  max_usd: string | null
  eur_per_usd: string | null
  quality_pct: string | null
  tool_success_pct: string | null
  latency_p50_ms: number | null
  latency_p95_ms: number | null
  cost_per_case_eur: string | null
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: string | null
  judge_cost_usd: string | null
}

export interface BenchmarkResult {
  case_id: string
  ok: boolean
  score: string
  outcome: string
  code: string
  detail: string | null
  latency_ms: number
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: string | null
  /** The answer to a fictional test question, for the sample by hand. */
  answer: string | null
}

export interface BenchmarkRunDetail extends BenchmarkRun {
  results: BenchmarkResult[]
}

/** Who may read a document: everyone if public, otherwise a role and an area must match (decision 0047). */
export interface AccessTags {
  public: boolean
  roles: string[]
  areas: string[]
}

export interface KnowledgeDocument {
  source: string
  external_id: string
  title: string
  access: AccessTags
  synced_at: string
  /** Only articles can be changed, and only by those decision 0047 allows. */
  editable: boolean
}

export interface KnowledgeList {
  overview: { public: number; support: number; finance: number; management_only: number; total: number }
  documents: KnowledgeDocument[]
  may_create: boolean
}

export interface ArticleChange {
  version: number
  action: string
  title: string
  text: string
  access: AccessTags
  changed_at: string
  changed_by_name: string | null
}

/** A mail of the agent's mailbox as the index holds it (decision 0060). */
export interface MailEntry {
  source: string
  external_id: string
  subject: string
  sender: string
  recipients: string[]
  cc: string[]
  received: string
  thread: string
  text: string
  /** No proposal: the sender had reached the daily limit that day (decision 0064). */
  sender_limit_reached?: boolean
}

/** What the agent may use when it answers a mail of this address or domain (decision 0063). */
export type ContactLevel = 'blocked' | 'public' | 'own'

export interface ContactEntry {
  id: string
  pattern: string
  level: ContactLevel
  customer_id: string | null
  customer_name: string | null
  version: number
  changed_at: string
  changed_by_name: string | null
}

export interface ContactChange {
  id: string
  pattern: string
  action: 'create' | 'update' | 'delete'
  old_level: ContactLevel | null
  new_level: ContactLevel | null
  old_customer_id: string | null
  new_customer_id: string | null
  changed_at: string
  changed_by_name: string | null
}

export interface Contacts {
  entries: ContactEntry[]
  history: ContactChange[]
}

export interface CustomerOption {
  id: string
  name: string
}

export interface MailTemplate {
  id: string
  title: string
  text: string
}

export interface NewMail {
  recipients: string[]
  cc: string[]
  subject: string
  text: string
}

export interface Article {
  id: string
  /** A mail template is an article the agent fills in for a mail (decision 0060). */
  kind: 'article' | 'mail_template'
  title: string
  text: string
  access: AccessTags
  version: number
  updated_at: string
  updated_by_name: string | null
  may_edit_text: boolean
  may_manage: boolean
  history: ArticleChange[]
}

export interface KnowledgeDocumentDetail {
  document: KnowledgeDocument
  sections: { heading: string; content: string }[]
  article: Article | null
}

/** One operating value as text, as in `.env` (decisions 0034, 0046). */
export interface ConfigEntry {
  key: string
  value: string
  /** The value from `.env`; null where there is none to go back to (retention period). */
  start_value: string | null
  changed: boolean
  changed_at: string | null
  changed_by_name: string | null
}

export interface ConfigPage {
  entries: ConfigEntry[]
  /** Only shown: changing them needs a restart. */
  info: {
    model_mode: string
    region: string
    vertex_project: string
    vertex_location: string
    models: Record<string, string>
    model_labels: Record<string, string>
  }
  /** Pending and approved, not yet executed approvals per system they write to (decisions 0030, 0055). */
  open_approvals: Record<string, number>
  /** The ticket systems that are set up now and may be chosen (decisions 0030, 0053). */
  usable_ticket_systems: string[]
  /** Every system that is set up now, of all kinds (decision 0055). */
  usable_systems: string[]
}

export interface ConfigChange {
  id: string
  key: string
  action: string
  old_value: string
  new_value: string
  changed_at: string
  changed_by_name: string | null
}

/** A tile of the start page on a grid of 12 columns (decision 0051). */
export interface DashboardTile {
  id: string
  x: number
  y: number
  w: number
  h: number
}

/** allowed: the tiles this person may add; source: own layout, management's default or the built-in one. */
export interface DashboardLayout {
  currency: Currency
  tiles: DashboardTile[]
  allowed: string[]
  source: 'own' | 'role' | 'built_in'
  may_manage: boolean
}

export interface RoleDefault {
  role: string
  tiles: DashboardTile[]
  allowed: string[]
  changed: boolean
}

/** One day (UTC); costs only for management. */
export interface DayHistory {
  day: string
  cases_created: number
  cases_completed: number
  approved: number
  rejected: number
  lapsed: number
  errors: number
  costs_usd: string | null
}

async function request<T>(
  path: string,
  method: 'GET' | 'POST' | 'PUT' | 'DELETE' = 'GET',
  body?: unknown,
): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (method !== 'GET' && csrfToken !== null) headers.set('X-CSRF-Token', csrfToken)
  const init: RequestInit = { method, headers, credentials: 'same-origin' }
  if (body !== undefined) init.body = JSON.stringify(body)
  return send<T>(path, init)
}

/** An invoice file as the raw body; the server decides by the content, not by the name. */
async function upload<T>(path: string, file: File, requestId: string): Promise<T> {
  const headers = new Headers({
    Accept: 'application/json',
    'Content-Type': file.type === 'application/pdf' ? 'application/pdf' : 'application/xml',
    'X-Request-Id': requestId,
    'X-File-Name': encodeURIComponent(file.name),
  })
  if (csrfToken !== null) headers.set('X-CSRF-Token', csrfToken)
  return send<T>(path, { method: 'POST', headers, credentials: 'same-origin', body: file })
}

/** A JSON request with a request ID: sending twice never creates a second case. */
async function requestOnce<T>(path: string, requestId: string, body?: unknown): Promise<T> {
  const headers = new Headers({ Accept: 'application/json', 'X-Request-Id': requestId })
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (csrfToken !== null) headers.set('X-CSRF-Token', csrfToken)
  const init: RequestInit = { method: 'POST', headers, credentials: 'same-origin' }
  if (body !== undefined) init.body = JSON.stringify(body)
  return send<T>(path, init)
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) {
    let message = `Fehler ${response.status}`
    try {
      const data: unknown = await response.json()
      if (typeof data === 'object' && data !== null && 'detail' in data && typeof data.detail === 'string') {
        message = data.detail
      }
    } catch {
      // response without JSON body
    }
    throw new ApiError(response.status, message)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  session: () => request<SessionState>('/api/auth/session'),
  login: (email: string, password: string) =>
    request<{ stage: Stage }>('/api/auth/login', 'POST', { email, password }),
  startTotpSetup: (setupCode: string) =>
    request<TotpSetup>('/api/auth/totp/setup', 'POST', { setup_code: setupCode }),
  confirmTotp: (code: string) =>
    request<{ stage: Stage; recovery_codes: string[] }>('/api/auth/totp/confirm', 'POST', { code }),
  verifyTotp: (input: { code: string } | { recovery_code: string }) =>
    request<{ stage: Stage }>('/api/auth/totp/verify', 'POST', input),
  logout: () => request<undefined>('/api/auth/logout', 'POST'),
  changePassword: (current: string, next: string) =>
    request<undefined>('/api/auth/password', 'POST', { current_password: current, new_password: next }),
  cases: () => request<CaseSummary[]>('/api/cases'),
  case: (id: string) => request<CaseDetail>(`/api/cases/${encodeURIComponent(id)}`),
  createCase: (requestId: string, text: string, model: string | null) =>
    request<CaseSummary>('/api/cases', 'POST', { request_id: requestId, text, model }),
  models: () => request<Models>('/api/models'),
  approvals: (scope: 'open' | 'all') => request<Approval[]>(`/api/approvals?scope=${scope}`),
  approval: (id: string) => request<Approval>(`/api/approvals/${encodeURIComponent(id)}`),
  decide: (id: string, decision: Decision) =>
    request<Approval>(`/api/approvals/${encodeURIComponent(id)}/decision`, 'POST', decision),
  resolve: (id: string, input: ResolutionInput) =>
    request<Approval>(`/api/approvals/${encodeURIComponent(id)}/resolution`, 'POST', input),
  ticketOptions: () => request<TicketOptions>('/api/ticket-options'),
  invoiceOptions: () => request<InvoiceOptions>('/api/invoice-options'),
  invoices: () => request<Invoice[]>('/api/invoices'),
  invoice: (caseId: string) => request<Invoice>(`/api/invoices/${encodeURIComponent(caseId)}`),
  uploadInvoice: (file: File, requestId: string) => upload<Invoice>('/api/invoices', file, requestId),
  conversations: () => request<ConversationSummary[]>('/api/conversations'),
  conversation: (id: string) => request<Conversation>(`/api/conversations/${encodeURIComponent(id)}`),
  startConversation: (requestId: string, text: string, model: string | null) =>
    request<Conversation>('/api/conversations', 'POST', { request_id: requestId, text, model }),
  postMessage: (id: string, requestId: string, text: string, model: string | null) =>
    request<Conversation>(`/api/conversations/${encodeURIComponent(id)}/messages`, 'POST', {
      request_id: requestId,
      text,
      model,
    }),
  slackLink: () => request<SlackLink>('/api/slack/link'),
  overview: () => request<Overview>('/api/overview'),
  dashboardLayout: () => request<DashboardLayout>('/api/dashboard/layout'),
  saveDashboardLayout: (tiles: DashboardTile[]) =>
    request<DashboardLayout>('/api/dashboard/layout', 'PUT', { tiles }),
  resetDashboardLayout: () => request<DashboardLayout>('/api/dashboard/layout', 'DELETE'),
  roleDefault: (role: string) => request<RoleDefault>(`/api/dashboard/roles/${encodeURIComponent(role)}`),
  saveRoleDefault: (role: string, tiles: DashboardTile[], allowed: string[]) =>
    request<RoleDefault>(`/api/dashboard/roles/${encodeURIComponent(role)}`, 'PUT', { tiles, allowed }),
  dashboardHistory: (days: number) => request<DayHistory[]>(`/api/dashboard/history?days=${days}`),
  setCurrency: (currency: Currency) => request<DashboardLayout>('/api/dashboard/currency', 'PUT', { currency }),
  modelUsage: (days: number) => request<ModelUsage[]>(`/api/dashboard/models?days=${days}`),
  taskCosts: (days: number) => request<TaskCost[]>(`/api/dashboard/task-costs?days=${days}`),
  approvalBalance: (days: number) => request<ApprovalBalance>(`/api/dashboard/approvals?days=${days}`),
  knowledgeStatus: () => request<SourceStatus[]>('/api/knowledge/status'),
  pipelines: () => request<PipelineStatus[]>('/api/pipelines'),
  connectionTemplates: () => request<ConnectionTemplate[]>('/api/pipelines/templates'),
  connections: () => request<Connection[]>('/api/pipelines/connections'),
  /** The values carry credentials: sent once, never kept by the page. */
  connect: (system: string, site: string, values: Record<string, string>) =>
    request<Connection>('/api/pipelines/connections', 'POST', { system, site, values }),
  disconnect: (system: string) =>
    request<Connection>(`/api/pipelines/connections/${encodeURIComponent(system)}`, 'DELETE'),
  /** Gmail (decision 0060): the address of Google's sign-in; the browser goes there. */
  googleStart: () => request<{ url: string }>('/api/pipelines/oauth/google/start', 'POST'),
  /** What Google sent back; only the admin who started the sign-in finishes it, once. */
  googleFinish: (state: string, code: string) =>
    request<Connection>('/api/pipelines/oauth/google/finish', 'POST', { state, code }),
  benchmarkRuns: () => request<BenchmarkRun[]>('/api/benchmark/runs'),
  benchmarkRun: (id: string) => request<BenchmarkRunDetail>(`/api/benchmark/runs/${encodeURIComponent(id)}`),
  slackLinkCode: () => request<LinkCode>('/api/slack/link-code', 'POST'),
  slackUnlink: () => request<SlackLink>('/api/slack/unlink', 'POST'),
  knowledgeDocuments: (query: string, source: string) => {
    const params = new URLSearchParams()
    if (query !== '') params.set('q', query)
    if (source !== '') params.set('source', source)
    const search = params.toString()
    return request<KnowledgeList>(`/api/knowledge/documents${search === '' ? '' : `?${search}`}`)
  },
  /** File IDs contain folders: each part is encoded on its own. */
  knowledgeDocument: (source: string, externalId: string) =>
    request<KnowledgeDocumentDetail>(
      `/api/knowledge/documents/${encodeURIComponent(source)}/${externalId.split('/').map(encodeURIComponent).join('/')}`,
    ),
  mails: () => request<MailEntry[]>('/api/mail/messages'),
  mailTemplates: () => request<MailTemplate[]>('/api/mail/templates'),
  replyMail: (source: string, externalId: string, requestId: string) =>
    requestOnce<CaseSummary>(
      `/api/mail/messages/${encodeURIComponent(source)}/${encodeURIComponent(externalId)}/reply`,
      requestId,
    ),
  writeMail: (requestId: string, input: NewMail) => requestOnce<CaseSummary>('/api/mail/new', requestId, input),
  draftMail: (requestId: string, input: { recipients: string[]; wish: string }) =>
    requestOnce<CaseSummary>('/api/mail/draft', requestId, input),
  contacts: () => request<Contacts>('/api/contacts'),
  customers: (query: string) => request<CustomerOption[]>(`/api/contacts/customers?q=${encodeURIComponent(query)}`),
  createContact: (input: { pattern: string; level: ContactLevel; customer_id: string | null }) =>
    request<Contacts>('/api/contacts', 'POST', input),
  updateContact: (id: string, input: { level: ContactLevel; customer_id: string | null; version: number }) =>
    request<Contacts>(`/api/contacts/${encodeURIComponent(id)}`, 'PUT', input),
  deleteContact: (id: string, version: number) =>
    request<Contacts>(`/api/contacts/${encodeURIComponent(id)}?version=${version}`, 'DELETE'),
  createArticle: (input: { title: string; text: string; kind?: Article['kind'] } & AccessTags) =>
    request<Article>('/api/knowledge/articles', 'POST', input),
  editArticle: (id: string, title: string, text: string, expectedVersion: number) =>
    request<Article>(`/api/knowledge/articles/${encodeURIComponent(id)}`, 'POST', {
      title,
      text,
      expected_version: expectedVersion,
    }),
  changeArticleAccess: (id: string, access: AccessTags, expectedVersion: number) =>
    request<Article>(`/api/knowledge/articles/${encodeURIComponent(id)}/access`, 'POST', {
      ...access,
      expected_version: expectedVersion,
    }),
  revertArticle: (id: string, version: number, expectedVersion: number) =>
    request<Article>(`/api/knowledge/articles/${encodeURIComponent(id)}/revert`, 'POST', {
      version,
      expected_version: expectedVersion,
    }),
  archiveArticle: (id: string, expectedVersion: number) =>
    request<undefined>(`/api/knowledge/articles/${encodeURIComponent(id)}/archive`, 'POST', {
      expected_version: expectedVersion,
    }),
  config: () => request<ConfigPage>('/api/config'),
  configHistory: () => request<ConfigChange[]>('/api/config/history'),
  /** `expected` is the value the page showed; another one means someone changed it meanwhile. */
  setConfig: (key: string, value: string, expected: string) =>
    request<ConfigPage>(`/api/config/${encodeURIComponent(key)}`, 'POST', { value, expected }),
  resetConfig: (key: string, expected: string) =>
    request<ConfigPage>(`/api/config/${encodeURIComponent(key)}/reset`, 'POST', { expected }),
}
