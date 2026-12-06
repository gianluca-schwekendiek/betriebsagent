import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { DashboardTile, DayHistory } from '../api/client'
import { renderApp, startPage } from '../test/app'

// jsdom has no canvas: the chart shows its labels and series as attributes instead.
vi.mock('react-chartjs-2', () => ({
  Bar: (props: { 'aria-label': string; data: { labels: string[]; datasets: { label: string }[] } }) => (
    <div
      role="img"
      aria-label={props['aria-label']}
      data-labels={props.data.labels.join(',')}
      data-series={props.data.datasets.map((set) => set.label).join(',')}
    />
  ),
}))

afterEach(() => {
  vi.unstubAllGlobals()
})

const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }
const PANELS = ['Ausgeblendete Kacheln', 'Nur für die Leitung']

/** The titles of the tiles in reading order. */
function tileTitles(): string[] {
  return within(screen.getByRole('main'))
    .getAllByRole('heading', { level: 2 })
    .map((heading) => heading.textContent ?? '')
    .filter((title) => !PANELS.includes(title))
}

it('saves the own arrangement: hide, add, move and resize, then finish', async () => {
  const sent = renderApp('/', {
    'PUT /api/dashboard/layout': (body) => ({
      body: { ...startPage(['employee']), tiles: (body as { tiles: DashboardTile[] }).tiles, source: 'own' },
    }),
  })
  expect(await screen.findByRole('heading', { name: 'Willkommen, Testnutzer Mitarbeiter' })).toBeInTheDocument()
  expect(within(screen.getByRole('main')).getByText('Mitarbeiter · Support')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Anpassen' }))
  expect(screen.getByRole('button', { name: 'Fertig' })).toHaveAttribute('aria-pressed', 'true')
  expect(screen.queryByRole('region', { name: 'Standard für eine Rolle' })).toBeNull()

  await userEvent.click(screen.getByRole('button', { name: 'Wartet auf dich ausblenden' }))
  const hidden = screen.getByRole('region', { name: 'Ausgeblendete Kacheln' })
  expect(within(hidden).getAllByRole('button').map((button) => button.textContent)).toEqual([
    'Wartet auf dich',
    'Vorgänge je Tag',
    'Freigaben je Tag',
    'Fehler je Tag',
  ])
  await userEvent.click(within(hidden).getByRole('button', { name: 'Vorgänge je Tag' }))
  await userEvent.click(screen.getByRole('button', { name: 'Fehler nach vorn' }))
  await userEvent.click(screen.getByRole('button', { name: 'Größe von Offene Freigaben ändern' }))
  expect(tileTitles()).toEqual([
    'Fehler',
    'Offene Freigaben',
    'Vorgänge nach Ablauf',
    'Zuletzt geändert',
    'Schnellaktionen',
    'Vorgänge je Tag',
  ])

  await userEvent.click(screen.getByRole('button', { name: 'Fertig' }))
  expect(sent).toEqual([
    {
      path: '/api/dashboard/layout',
      body: {
        tiles: [
          { id: 'open_approvals', x: 3, y: 0, w: 6, h: 3 },
          { id: 'errors', x: 0, y: 0, w: 3, h: 3 },
          { id: 'case_status', x: 6, y: 0, w: 3, h: 3 },
          { id: 'recent', x: 6, y: 3, w: 6, h: 6 },
          { id: 'actions', x: 0, y: 9, w: 3, h: 4 },
          { id: 'cases_chart', x: 0, y: 13, w: 6, h: 6 },
        ],
      },
    },
  ])
  expect(await screen.findByRole('button', { name: 'Anpassen' })).toHaveAttribute('aria-pressed', 'false')
})

it('restores the standard of the role', async () => {
  const role = { tiles: [{ id: 'recent', x: 0, y: 0, w: 12, h: 4 }], allowed: ['recent'], source: 'role' }
  const sent = renderApp('/', { 'DELETE /api/dashboard/layout': () => ({ body: { ...role, may_manage: false } }) })
  await userEvent.click(await screen.findByRole('button', { name: 'Anpassen' }))
  await userEvent.click(screen.getByRole('button', { name: 'Standard wiederherstellen' }))
  await waitFor(() => expect(tileTitles()).toEqual(['Zuletzt geändert']))
  expect(sent.map((request) => request.path)).toEqual(['/api/dashboard/layout'])
})

it('lets management set the tiles of a role; the cost tiles stay with management', async () => {
  const sent = renderApp(
    '/',
    {
      'GET /api/dashboard/roles/employee': () => ({
        body: { role: 'employee', tiles: [], allowed: ['waiting', 'actions'], changed: true },
      }),
      'GET /api/dashboard/roles/accounting': () => ({
        body: { role: 'accounting', tiles: [], allowed: ['recent'], changed: false },
      }),
      'PUT /api/dashboard/roles/accounting': (body) => ({ body: { role: 'accounting', ...(body as object), changed: true } }),
    },
    MANAGEMENT,
  )
  expect(await screen.findByRole('heading', { name: 'Modellkosten heute (UTC)' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Anpassen' }))
  const panel = screen.getByRole('region', { name: 'Standard für eine Rolle' })
  await waitFor(() => expect(within(panel).getByRole('checkbox', { name: 'Wartet auf dich' })).toBeChecked())
  expect(within(panel).getByRole('checkbox', { name: 'Zuletzt geändert' })).not.toBeChecked()
  expect(within(panel).queryByRole('checkbox', { name: /Modellkosten/ })).toBeNull()

  await userEvent.selectOptions(within(panel).getByRole('combobox', { name: 'Rolle' }), 'accounting')
  await waitFor(() => expect(within(panel).getByRole('checkbox', { name: 'Zuletzt geändert' })).toBeChecked())
  await userEvent.click(within(panel).getByRole('checkbox', { name: 'Offene Freigaben' }))
  await userEvent.click(within(panel).getByRole('button', { name: 'Diese Anordnung als Standard der Rolle speichern' }))
  expect(await within(panel).findByText(/^Gespeichert\./)).toBeInTheDocument()
  expect(sent).toEqual([
    {
      path: '/api/dashboard/roles/accounting',
      body: {
        tiles: [
          { id: 'open_approvals', x: 0, y: 0, w: 3, h: 3 },
          { id: 'recent', x: 6, y: 3, w: 6, h: 6 },
        ],
        allowed: ['recent', 'open_approvals'],
      },
    },
  ])
})

it('shows the charts per day for 7 or 30 days', async () => {
  const days = (count: number): DayHistory[] =>
    Array.from({ length: count }, (_, index) => ({
      day: `2026-11-${String(index + 1).padStart(2, '0')}`,
      cases_created: index,
      cases_completed: 0,
      approved: 0,
      rejected: 0,
      lapsed: 0,
      errors: 0,
      costs_usd: null,
    }))
  renderApp('/', {
    'GET /api/dashboard/layout': () => ({
      body: { ...startPage(['employee']), tiles: [{ id: 'cases_chart', x: 0, y: 0, w: 6, h: 6 }] },
    }),
    'GET /api/dashboard/history?days=7': () => ({ body: days(7) }),
    'GET /api/dashboard/history?days=30': () => ({ body: days(30) }),
  })
  await waitFor(() =>
    expect(screen.getByRole('img', { name: 'Vorgänge je Tag, 7 Tage' })).toHaveAttribute(
      'data-labels',
      '01.11,02.11,03.11,04.11,05.11,06.11,07.11',
    ),
  )
  expect(screen.getByRole('img')).toHaveAttribute('data-series', 'Neu,Abgeschlossen')
  await userEvent.click(screen.getByRole('button', { name: '30 Tage' }))
  expect(screen.getByRole('button', { name: '30 Tage' })).toHaveAttribute('aria-pressed', 'true')
  await waitFor(() =>
    expect(screen.getByRole('img', { name: 'Vorgänge je Tag, 30 Tage' }).getAttribute('data-labels')?.split(',')).toHaveLength(
      30,
    ),
  )
})

it('says so when the start page cannot be read', async () => {
  renderApp('/', {
    'GET /api/dashboard/layout': () => ({ status: 503, body: { detail: 'Gerade nicht erreichbar.' } }),
  })
  expect(await screen.findByText('Gerade nicht erreichbar.')).toBeInTheDocument()
})
