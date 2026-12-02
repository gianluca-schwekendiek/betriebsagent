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
  assignees: { name: string; id: string }[]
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
}

export interface ConversationSummary {
  id: string
  channel: 'web' | 'slack'
  title: string
  created_at: string
  updated_at: string
}

/** busy: the AI still works on the last message; the next one has to wait. */
export interface Conversation extends ConversationSummary {
  busy: boolean
  messages: ChatMessage[]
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

async function request<T>(path: string, method: 'GET' | 'POST' = 'GET', body?: unknown): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (method !== 'GET' && csrfToken !== null) headers.set('X-CSRF-Token', csrfToken)
  const init: RequestInit = { method, headers, credentials: 'same-origin' }
  if (body !== undefined) init.body = JSON.stringify(body)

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
  startTotpSetup: () => request<TotpSetup>('/api/auth/totp/setup', 'POST'),
  confirmTotp: (code: string) =>
    request<{ stage: Stage; recovery_codes: string[] }>('/api/auth/totp/confirm', 'POST', { code }),
  verifyTotp: (input: { code: string } | { recovery_code: string }) =>
    request<{ stage: Stage }>('/api/auth/totp/verify', 'POST', input),
  logout: () => request<undefined>('/api/auth/logout', 'POST'),
  cases: () => request<CaseSummary[]>('/api/cases'),
  case: (id: string) => request<CaseDetail>(`/api/cases/${encodeURIComponent(id)}`),
  createCase: (requestId: string, text: string) =>
    request<CaseSummary>('/api/cases', 'POST', { request_id: requestId, text }),
  approvals: (scope: 'open' | 'all') => request<Approval[]>(`/api/approvals?scope=${scope}`),
  approval: (id: string) => request<Approval>(`/api/approvals/${encodeURIComponent(id)}`),
  decide: (id: string, decision: Decision) =>
    request<Approval>(`/api/approvals/${encodeURIComponent(id)}/decision`, 'POST', decision),
  resolve: (id: string, input: ResolutionInput) =>
    request<Approval>(`/api/approvals/${encodeURIComponent(id)}/resolution`, 'POST', input),
  ticketOptions: () => request<TicketOptions>('/api/ticket-options'),
  conversations: () => request<ConversationSummary[]>('/api/conversations'),
  conversation: (id: string) => request<Conversation>(`/api/conversations/${encodeURIComponent(id)}`),
  startConversation: (requestId: string, text: string) =>
    request<Conversation>('/api/conversations', 'POST', { request_id: requestId, text }),
  postMessage: (id: string, requestId: string, text: string) =>
    request<Conversation>(`/api/conversations/${encodeURIComponent(id)}/messages`, 'POST', {
      request_id: requestId,
      text,
    }),
  slackLink: () => request<SlackLink>('/api/slack/link'),
  slackLinkCode: () => request<LinkCode>('/api/slack/link-code', 'POST'),
  slackUnlink: () => request<SlackLink>('/api/slack/unlink', 'POST'),
}
