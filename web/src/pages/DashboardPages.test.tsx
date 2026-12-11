import { screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { DashboardTile, Overview, PipelineStatus, SourceStatus } from '../api/client'
import userEvent from '@testing-library/user-event'
import { renderApp } from '../test/app'
import { costSummary } from '../work/costs'

afterEach(() => {
  vi.unstubAllGlobals()
})

const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }

function overview(changes: Partial<Overview> = {}): Overview {
  return {
    cases: [
      { task: 'triage', status: 'completed', count: 2 },
      { task: 'triage', status: 'waiting', count: 1 },
      { task: 'phone', status: 'needs_human', count: 1 },
    ],
    open_approvals: 1,
    problems: [{ kind: 'model.called', code: 'model_error', count: 3 }],
    problem_hours: 24,
    costs: null,
    ...changes,
  }
}

it('shows the overview of the own areas without costs for employees', async () => {
  renderApp('/', { 'GET /api/overview': () => ({ body: overview() }) })
  const cases = await screen.findByRole('heading', { name: 'Vorgänge nach Ablauf' })
  const panel = within(cases.closest('section') as HTMLElement)
  // The status as its icon after the number; the word stays as name and tooltip (11.12.2026).
  const triage = panel.getByText('Ticket-Triage (Chat, Slack)').closest('li') as HTMLElement
  expect(triage.textContent).toBe('Ticket-Triage (Chat, Slack)21')
  expect(within(triage).getByRole('img', { name: 'Abgeschlossen' })).toBeInTheDocument()
  expect(within(triage).getByRole('img', { name: 'Wartet auf Freigabe oder Ausführung' })).toBeInTheDocument()
  expect(panel.getByRole('img', { name: 'An einen Menschen übergeben' })).toBeInTheDocument()
  expect(screen.getByText('1 warten auf eine Entscheidung.')).toBeInTheDocument()
  expect(screen.getByText(/Modellaufruf \(model_error\): 3/)).toBeInTheDocument()
  expect(screen.queryByText('Modellkosten heute (UTC)')).not.toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Hauptnavigation' })
  // Knowledge is for everyone by their rights (decision 0047); the sync status stays with management.
  expect(within(nav).getByRole('link', { name: 'Wissen' })).toHaveAttribute('href', '/wissen')
  expect(within(nav).queryByRole('link', { name: 'Pipelines' })).not.toBeInTheDocument()
})

it('shows management the costs of the day and the pages for all areas', async () => {
  const costs = { estimated_usd: '0.0123', limit_usd: '2', mode: 'live', eur_per_usd: null, eur_per_usd_since: null } as const
  renderApp('/', { 'GET /api/overview': () => ({ body: overview({ costs, problems: [] }) }) }, MANAGEMENT)
  expect(await screen.findByText('Modellkosten heute (UTC)')).toBeInTheDocument()
  expect(screen.getByText(/0,0123/)).toBeInTheDocument()
  expect(screen.getByText(/2,00/)).toBeInTheDocument()
  // Limit and mode on one short line, so the tile needs no scroll bar.
  expect(screen.getByText(/Grenze 2,00.* · Echte Modelle/)).toBeInTheDocument()
  expect(screen.getByText('Keine Fehler.')).toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Hauptnavigation' })
  expect(within(nav).getByRole('link', { name: 'Wissen' })).toHaveAttribute('href', '/wissen')
  expect(within(nav).getByRole('link', { name: 'Pipelines' })).toHaveAttribute('href', '/pipelines')
})

it('lists the knowledge sources with the changes of their last run', async () => {
  const sources: SourceStatus[] = [
    {
      source: 'tickets',
      last_run_at: '2026-12-04T10:00:00Z',
      last_success_at: null,
      code: 'source_error',
      documents: 12,
      updated: null,
      deleted: null,
      failed: null,
    },
    {
      source: 'files',
      last_run_at: '2026-12-04T10:00:00Z',
      last_success_at: '2026-12-04T10:00:00Z',
      code: null,
      documents: 13,
      updated: 2,
      deleted: 1,
      failed: 0,
    },
  ]
  renderApp('/wissen', { 'GET /api/knowledge/status': () => ({ body: sources }) }, MANAGEMENT)
  const tickets = (await screen.findByRole('heading', { name: 'Tickets' })).closest('li') as HTMLElement
  expect(within(tickets).getByText(/Quelle nicht lesbar/)).toBeInTheDocument()
  expect(within(tickets).getByText('– aktualisiert, – gelöscht, – fehlgeschlagen')).toBeInTheDocument()
  // The state as an icon in its colour, named for screen readers (decision 0051).
  expect(within(tickets).getByRole('img', { name: 'gestört' })).toHaveClass('text-err')
  const files = screen.getByRole('heading', { name: 'Dateien' }).closest('li') as HTMLElement
  expect(within(files).getByRole('img', { name: 'in Ordnung' })).toHaveClass('text-ok')
  expect(within(files).getByText('13')).toBeInTheDocument()
  expect(within(files).getByText('2 aktualisiert, 1 gelöscht, 0 fehlgeschlagen')).toBeInTheDocument()
})

it('lists the pipelines with their last call and the failures of the day', async () => {
  const pipelines: PipelineStatus[] = [
    {
      system: 'jira',
      direction: 'write',
      last_run_at: '2026-12-04T10:00:00Z',
      code: 'ok',
      duration_ms: 310,
      last_ok_at: '2026-12-04T10:00:00Z',
      last_error_at: '2026-12-04T09:00:00Z',
      last_error_code: 'outcome_unknown',
      failures: 2,
      failures_since: '2026-12-04T08:00:00Z',
    },
  ]
  renderApp('/pipelines', { 'GET /api/pipelines': () => ({ body: pipelines }) }, MANAGEMENT)
  const jira = (await screen.findByRole('heading', { name: 'jira, schreiben' })).closest('li') as HTMLElement
  expect(within(jira).getByText(/erfolgreich, 310 ms/)).toBeInTheDocument()
  expect(within(jira).getByText(/2 seit/)).toBeInTheDocument()
  expect(within(jira).getByText(/Ergebnis des Schreibens unklar/)).toBeInTheDocument()
  expect(within(jira).getByRole('img', { name: 'in Ordnung' })).toHaveAttribute('title', 'in Ordnung')
})

it('shows the refusal of the server instead of the pages for other roles', async () => {
  renderApp('/pipelines', { 'GET /api/pipelines': () => ({ status: 403, body: { detail: 'Keine Berechtigung.' } }) })
  expect(await screen.findByText('Keine Berechtigung.')).toBeInTheDocument()
})

it('sums the model calls of a case and names those without costs', () => {
  const call = {
    id: 'e',
    kind: 'model.called',
    actor: 'agent',
    actor_name: null,
    code: 'ok',
    tool: null,
    model: 'm',
    created_at: '2026-12-04T10:00:00Z',
  } as const
  expect(costSummary([])).toBeNull()
  expect(
    costSummary([
      { ...call, duration_ms: 100, input_tokens: 10, output_tokens: 5, cost_usd: '0.001' },
      { ...call, duration_ms: 50, input_tokens: null, output_tokens: null, cost_usd: null },
    ]),
  ).toBe('2 Modellaufrufe · geschätzt 0,001\u00a0$ · 15 Tokens · 150 ms · 1 ohne Kostenangabe')
})

const COSTS = { estimated_usd: '0.5', limit_usd: '2', mode: 'live', eur_per_usd: '0.9', eur_per_usd_since: null } as const

function layout(tiles: DashboardTile[], currency: 'USD' | 'EUR' = 'USD') {
  return { currency, tiles, allowed: tiles.map((tile) => tile.id), source: 'own', may_manage: true }
}

it('shows the model costs in euro after the switch and saves the choice', async () => {
  let currency: 'USD' | 'EUR' = 'USD'
  const tiles = [{ id: 'costs', x: 0, y: 0, w: 3, h: 4 }]
  const sent = renderApp(
    '/',
    {
      'GET /api/overview': () => ({ body: overview({ costs: COSTS, problems: [] }) }),
      'GET /api/dashboard/layout': () => ({ body: layout(tiles, currency) }),
      'PUT /api/dashboard/currency': (body) => {
        currency = (body as { currency: 'USD' | 'EUR' }).currency
        return { body: layout(tiles, currency) }
      },
    },
    MANAGEMENT,
  )
  expect(await screen.findByText(/0,50 \$/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: '€' }))
  // 0.5 USD at 0.9 euro per dollar.
  expect(await screen.findByText(/0,45 €/)).toBeInTheDocument()
  expect(screen.getByText(/Kurs 0,9 € je \$/)).toBeInTheDocument()
  expect(sent).toContainEqual({ path: '/api/dashboard/currency', body: { currency: 'EUR' } })
})

it('offers euro only with a rate', async () => {
  const tiles = [{ id: 'costs', x: 0, y: 0, w: 3, h: 4 }]
  renderApp(
    '/',
    {
      'GET /api/overview': () => ({ body: overview({ costs: { ...COSTS, eur_per_usd: null }, problems: [] }) }),
      'GET /api/dashboard/layout': () => ({ body: layout(tiles, 'EUR') }),
    },
    MANAGEMENT,
  )
  // Without a rate the costs stay in dollars, even if euro was chosen.
  expect(await screen.findByText(/0,50 \$/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '€' })).toBeDisabled()
})

it('shows the new tiles: models, system state, approval balance and costs per task', async () => {
  const tiles = [
    { id: 'model_usage', x: 0, y: 0, w: 6, h: 5 },
    { id: 'system_health', x: 6, y: 0, w: 6, h: 5 },
    { id: 'approval_balance', x: 0, y: 5, w: 3, h: 4 },
    { id: 'task_costs', x: 3, y: 5, w: 6, h: 5 },
  ]
  const pipelines: PipelineStatus[] = [
    {
      system: 'mock-tickets',
      direction: 'read',
      last_run_at: '2026-12-11T10:00:00Z',
      code: 'ok',
      duration_ms: 40,
      last_ok_at: '2026-12-11T10:00:00Z',
      last_error_at: null,
      last_error_code: null,
      failures: 0,
      failures_since: null,
    },
    {
      system: 'jira',
      direction: 'write',
      last_run_at: '2026-12-11T10:00:00Z',
      code: 'pipeline_error',
      duration_ms: 40,
      last_ok_at: null,
      last_error_at: '2026-12-11T10:00:00Z',
      last_error_code: 'pipeline_error',
      failures: 2,
      failures_since: '2026-12-11T09:00:00Z',
    },
  ]
  renderApp(
    '/',
    {
      'GET /api/overview': () => ({ body: overview({ costs: COSTS, problems: [] }) }),
      'GET /api/dashboard/layout': () => ({ body: layout(tiles) }),
      'GET /api/dashboard/models?days=1': () => ({
        body: [
          {
            model: 'vertex:eu:claude-sonnet-5-5',
            calls: 4,
            failed_calls: 1,
            input_tokens: 900,
            output_tokens: 80,
            cost_usd: '0.012',
            unpriced_calls: 0,
            median_ms: 1500,
          },
        ],
      }),
      'GET /api/pipelines': () => ({ body: pipelines }),
      'GET /api/knowledge/status': () => ({ body: [] }),
      'GET /api/dashboard/approvals?days=7': () => ({
        body: { days: 7, approved: 5, rejected: 2, lapsed: 1, median_minutes: 90 },
      }),
      'GET /api/dashboard/task-costs?days=7': () => ({
        body: [
          { task: 'invoice', cases: 3, cost_usd: '0.02', unpriced_calls: 1 },
          { task: 'deleted', cases: 1, cost_usd: '0.001', unpriced_calls: 0 },
        ],
      }),
    },
    MANAGEMENT,
  )
  const models = (await screen.findByRole('heading', { name: 'Modelle im Einsatz' })).closest('section') as HTMLElement
  expect(await within(models).findByText('claude-sonnet-5-5')).toBeInTheDocument()
  expect(within(models).getByText('4 Aufrufe')).toBeInTheDocument()
  expect(within(models).getByRole('img', { name: 'fehlgeschlagen' })).toBeInTheDocument()
  expect(within(models).getByText('1500 ms')).toBeInTheDocument()

  const health = screen.getByRole('heading', { name: 'Systemzustand' }).closest('section') as HTMLElement
  expect(await within(health).findByText('Pipelines: 1 von 2 in Ordnung')).toBeInTheDocument()
  expect(within(health).getByText('jira, schreiben: Fehler der Pipeline')).toBeInTheDocument()
  expect(within(health).getByText('Wissensabgleich: 0 von 0 Quellen in Ordnung')).toBeInTheDocument()

  const balance = screen.getByRole('heading', { name: 'Freigaben-Bilanz' }).closest('section') as HTMLElement
  expect(await within(balance).findByRole('img', { name: 'freigegeben' })).toBeInTheDocument()
  expect(within(balance).getByText(/Median\): 1,5 h/)).toBeInTheDocument()

  const tasks = screen.getByRole('heading', { name: 'Kosten je Aufgabe' }).closest('section') as HTMLElement
  expect(await within(tasks).findByText('Eingangsrechnungen')).toBeInTheDocument()
  expect(within(tasks).getByText('Gelöschte Vorgänge')).toBeInTheDocument()
  expect(within(tasks).getByText(/\+ 1 ohne Preis/)).toBeInTheDocument()
})
