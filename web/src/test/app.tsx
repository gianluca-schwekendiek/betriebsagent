import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { vi } from 'vitest'
import type {
  Approval,
  ApprovalAction,
  ApprovalCommon,
  CaseDetail,
  DashboardLayout,
  DashboardTile,
  Execution,
  TicketArgs,
} from '../api/client'
import { routes } from '../router'

export const ARGS: TicketArgs = {
  subject: 'Drucker defekt',
  description: 'Der Drucker druckt nicht.',
  category: 'technical',
  urgency: 'high',
  contact_id: null,
}

type CreateApproval = Extract<Approval, { action: 'create_ticket' }>

/** Stands in for the browser's WebSocket; it stays connecting until a test opens it. */
export class FakeSocket {
  static instances: FakeSocket[] = []
  onopen: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent<unknown>) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null
  closed = false
  readonly url: string

  constructor(url: string) {
    this.url = url
    FakeSocket.instances.push(this)
  }

  static latest(): FakeSocket {
    const socket = FakeSocket.instances.at(-1)
    if (socket === undefined) throw new Error('no live connection was opened')
    return socket
  }

  open(): void {
    this.onopen?.(new Event('open'))
  }

  receive(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }))
  }

  serverClose(code: number): void {
    this.onclose?.(new CloseEvent('close', { code }))
  }

  close(): void {
    this.closed = true
  }
}

/** An approval to create a ticket. */
export function approval(changes: Partial<CreateApproval> = {}): Approval {
  return { ...common(), action: 'create_ticket', proposed_args: ARGS, approved_args: null, ...changes }
}

/** An approval of another action, given with its arguments. */
export function changeApproval(
  action: Exclude<ApprovalAction, { action: 'create_ticket' }>,
  changes: Partial<ApprovalCommon> = {},
): Approval {
  return { ...common(), ...action, ...changes }
}

function common(): ApprovalCommon {
  return {
    id: 'a1',
    case_id: 'c1',
    action_version: 1,
    system: 'mock-tickets',
    fingerprint: 'f'.repeat(64),
    reason: 'Es gibt noch kein Ticket.',
    status: 'pending',
    requested_by: 'Testnutzer Mitarbeiter',
    created_at: '2026-11-30T10:00:00Z',
    expires_at: '2026-12-07T10:00:00Z',
    decided_by: null,
    decided_at: null,
    execute_until: null,
    execution: null,
    can_decide: true,
  }
}

export function execution(changes: Partial<Execution> = {}): Execution {
  return {
    started_at: '2026-11-30T10:05:00Z',
    deadline_at: '2026-11-30T10:07:00Z',
    outcome: 'unknown',
    outcome_code: 'no_result',
    external_id: null,
    finished_at: '2026-11-30T10:07:00Z',
    resolution: null,
    resolution_reason: null,
    resolved_by: null,
    resolved_at: null,
    late_outcome: null,
    late_external_id: null,
    ...changes,
  }
}

export function caseDetail(changes: Partial<CaseDetail> = {}): CaseDetail {
  return {
    id: 'c1',
    title: 'Der Drucker druckt nicht.',
    status: 'waiting',
    code: 'approval_requested',
    requested_by: 'Testnutzer Mitarbeiter',
    model: 'scripted',
    created_at: '2026-11-30T10:00:00Z',
    closed_at: null,
    task: 'support',
    request_text: 'Der Drucker druckt nicht.',
    answer_text: null,
    answer_sources: [],
    approvals: [],
    events: [],
    ...changes,
  }
}

export interface SentRequest {
  path: string
  body: unknown
}

type Answer = (body: unknown) => { status?: number; body: unknown }

/** The start page as the server builds it without an own layout; costs only for management. */
export function startPage(roles: string[]): DashboardLayout {
  const management = roles.includes('management')
  const tiles: DashboardTile[] = [
    { id: 'open_approvals', x: 0, y: 0, w: 3, h: 3 },
    { id: 'errors', x: 3, y: 0, w: 3, h: 3 },
    { id: 'case_status', x: 6, y: 0, w: 3, h: 3 },
    ...(management ? [{ id: 'costs', x: 9, y: 0, w: 3, h: 3 }] : []),
    { id: 'waiting', x: 0, y: 3, w: 6, h: 6 },
    { id: 'recent', x: 6, y: 3, w: 6, h: 6 },
    { id: 'actions', x: 0, y: 9, w: 3, h: 4 },
  ]
  const allowed = [...tiles.map((tile) => tile.id), 'cases_chart', 'approvals_chart', 'errors_chart']
  return { currency: 'USD', tiles, allowed, source: 'built_in', may_manage: management }
}

/** Renders the whole app for a signed-in user; `answers` replaces the server ("GET /api/…"). */
export function renderApp(
  path: string,
  answers: Record<string, Answer>,
  rights: { roles: string[]; areas: string[] } = { roles: ['employee'], areas: ['support'] },
): SentRequest[] {
  const sent: SentRequest[] = []
  FakeSocket.instances = []
  vi.stubGlobal('WebSocket', FakeSocket)
  const session = {
    stage: 'authenticated',
    csrf_token: 'csrf',
    user: {
      id: 'u1',
      email: 'mitarbeiter@beispiel.test',
      display_name: 'Testnutzer Mitarbeiter',
      ...rights,
    },
  }
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = input instanceof Request ? input.url : input.toString()
      const method = init?.method ?? 'GET'
      const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
      if (method !== 'GET') sent.push({ path: url, body })
      const answer = answers[`${method} ${url}`]
      let result: ReturnType<Answer> = { status: 404, body: { detail: 'Nicht gefunden.' } }
      if (answer !== undefined) result = answer(body)
      else if (url === '/api/auth/session') result = { body: session }
      else if (url === '/api/dashboard/layout') result = { body: startPage(rights.roles) }
      // Connected systems (decision 0053): none, unless a test answers otherwise.
      else if (url === '/api/pipelines/templates' || url === '/api/pipelines/connections') result = { body: [] }
      // A 204 has no content, as from the server; a Response with content and 204 is refused.
      if (result.status === 204) return new Response(null, { status: 204 })
      return new Response(JSON.stringify(result.body), {
        status: result.status ?? 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return sent
}
