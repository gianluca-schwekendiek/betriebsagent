import { screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { Overview, PipelineStatus, SourceStatus } from '../api/client'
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
  expect(panel.getByText(/2 Abgeschlossen · 1 Wartet auf Freigabe oder Ausführung/)).toBeInTheDocument()
  expect(panel.getByText(/1 An einen Menschen übergeben/)).toBeInTheDocument()
  expect(screen.getByText('1 warten auf eine Entscheidung.')).toBeInTheDocument()
  expect(screen.getByText(/Modellaufruf \(model_error\): 3/)).toBeInTheDocument()
  expect(screen.queryByText('Modellkosten heute (UTC)')).not.toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Hauptnavigation' })
  // Knowledge is for everyone by their rights (decision 0047); the sync status stays with management.
  expect(within(nav).getByRole('link', { name: 'Wissen' })).toHaveAttribute('href', '/wissen')
  expect(within(nav).queryByRole('link', { name: 'Pipelines' })).not.toBeInTheDocument()
})

it('shows management the costs of the day and the pages for all areas', async () => {
  const costs = { estimated_usd: '0.0123', limit_usd: '2', mode: 'live' } as const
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
