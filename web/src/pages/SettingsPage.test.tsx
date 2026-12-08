import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { ConfigChange, ConfigEntry, ConfigPage } from '../api/client'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

const ADMIN = { roles: ['management', 'admin'], areas: ['support', 'finance'] }
const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }

function entry(key: string, value: string, changes: Partial<ConfigEntry> = {}): ConfigEntry {
  return {
    key,
    value,
    start_value: value,
    changed: false,
    changed_at: null,
    changed_by_name: null,
    ...changes,
  }
}

function page(changes: Partial<ConfigPage> = {}): ConfigPage {
  return {
    entries: [
      entry('ticket_system', 'mock-tickets'),
      entry('ticket_assignees', 'Anna=a-1', {
        start_value: '',
        changed: true,
        changed_at: '2026-12-06T10:00:00Z',
        changed_by_name: 'Testnutzer Leitung',
      }),
      entry('ticket_assignees_jira', ''),
      entry('ticket_assignees_zammad', 'Team Support=3'),
      entry('agent_daily_cost_limit_usd', '2'),
      entry('chat_history_messages', '10'),
      entry('chat_history_chars', '8000'),
      entry('retention_days', '', { start_value: null }),
      entry('retention_days_articles', '90', { start_value: null }),
      entry('retention_days_settings_history', '', { start_value: null }),
    ],
    info: { model_mode: 'bedrock', region: 'eu-central-1', models: { triage: 'eu.anthropic.claude-haiku' } },
    open_approvals: { jira: 0, 'mock-tickets': 2 },
    usable_ticket_systems: ['jira', 'mock-tickets'],
    ...changes,
  }
}

const HISTORY: ConfigChange[] = [
  {
    id: 'h2',
    key: 'retention_days',
    action: 'set',
    old_value: '',
    new_value: '30',
    changed_at: '2026-12-06T11:00:00Z',
    changed_by_name: null,
  },
  {
    id: 'h1',
    key: 'ticket_assignees',
    action: 'set',
    old_value: '',
    new_value: 'Anna=a-1',
    changed_at: '2026-12-06T10:00:00Z',
    changed_by_name: 'Testnutzer Leitung',
  },
]

function answers(extra: Record<string, (body: unknown) => { status?: number; body: unknown }> = {}) {
  return {
    'GET /api/config': () => ({ body: page() }),
    'GET /api/config/history': () => ({ body: HISTORY }),
    ...extra,
  }
}

function setting(label: string): HTMLElement {
  return screen.getByLabelText(label).closest('li') as HTMLElement
}

it('has no link for management without the role admin, and shows the refusal of the server', async () => {
  const refused = () => ({ status: 403, body: { detail: 'Keine Berechtigung.' } })
  renderApp('/einstellungen', { 'GET /api/config': refused, 'GET /api/config/history': refused }, MANAGEMENT)
  const nav = await screen.findByRole('navigation', { name: 'Hauptnavigation' })
  expect(within(nav).getByRole('link', { name: 'Wissen' })).toBeInTheDocument()
  expect(within(nav).queryByRole('link', { name: 'Einstellungen' })).not.toBeInTheDocument()
  expect((await screen.findAllByRole('alert'))[0]).toHaveTextContent('Keine Berechtigung.')
})

it('shows admins the values, the fixed ones and the history', async () => {
  renderApp('/einstellungen', answers(), ADMIN)
  const adminNav = await screen.findByRole('navigation', { name: 'Hauptnavigation' })
  expect(within(adminNav).getByRole('link', { name: 'Einstellungen' })).toHaveAttribute('href', '/einstellungen')
  expect(await screen.findByLabelText('Chat-Verlauf: Anzahl Nachrichten')).toHaveValue('10')
  expect(screen.getByText('Nur zur Ansicht')).toBeInTheDocument()
  expect(screen.getByText('eu.anthropic.claude-haiku')).toBeInTheDocument()
  const history = screen.getByRole('heading', { name: 'Verlauf' }).closest('section') as HTMLElement
  expect(within(history).getByText(/geändert von leer auf Anna=a-1/)).toBeInTheDocument()
  // Without a person: changed on the command line (decision 0046).
  expect(within(history).getByText(/Kommandozeile/)).toBeInTheDocument()
})

it('sends the new value with the value the page showed', async () => {
  const sent = renderApp(
    '/einstellungen',
    answers({ 'POST /api/config/chat_history_messages': () => ({ body: page() }) }),
    ADMIN,
  )
  const field = await screen.findByLabelText('Chat-Verlauf: Anzahl Nachrichten')
  await userEvent.clear(field)
  await userEvent.type(field, '4')
  await userEvent.click(within(setting('Chat-Verlauf: Anzahl Nachrichten')).getByRole('button', { name: 'Speichern' }))
  expect(sent).toContainEqual({
    path: '/api/config/chat_history_messages',
    body: { value: '4', expected: '10' },
  })
})

it('asks for a confirmation before switching the ticket system', async () => {
  const sent = renderApp(
    '/einstellungen',
    answers({ 'POST /api/config/ticket_system': () => ({ body: page() }) }),
    ADMIN,
  )
  await userEvent.selectOptions(await screen.findByLabelText('Ticketsystem'), 'jira')
  const row = within(setting('Ticketsystem'))
  expect(row.getByText(/Offene Freigaben für mock-tickets: 2/)).toBeInTheDocument()
  // They keep their system while it is set up (decisions 0030, 0053).
  expect(row.getByText(/solange mock-tickets angeschlossen ist\. Neue Vorschläge gehen an jira/)).toBeInTheDocument()
  const save = row.getByRole('button', { name: 'Speichern' })
  expect(save).toBeDisabled()
  await userEvent.click(row.getByLabelText('Wechsel bestätigen'))
  await userEvent.click(save)
  expect(sent).toContainEqual({ path: '/api/config/ticket_system', body: { value: 'jira', expected: 'mock-tickets' } })
})

it('has one list of people per ticket system', async () => {
  renderApp('/einstellungen', answers({}), ADMIN)
  expect(await screen.findByLabelText('Zuständige für Tickets (mock-tickets)')).toHaveValue('Anna=a-1')
  expect(screen.getByLabelText('Zuständige für Tickets (Jira)')).toHaveValue('')
  expect(screen.getByLabelText('Zuständige für Tickets (Zammad)')).toHaveValue('Team Support=3')
})

it('offers only ticket systems that are set up', async () => {
  renderApp('/einstellungen', answers({}), ADMIN)
  await screen.findByLabelText('Ticketsystem')
  expect(screen.getByRole('option', { name: 'zammad (nicht angeschlossen)' })).toBeDisabled()
  expect(screen.getByRole('option', { name: 'jira' })).toBeEnabled()
  expect(screen.getByRole('option', { name: 'mock-tickets' })).toBeEnabled()
})

it('resets a changed value and shows a conflict', async () => {
  const sent = renderApp(
    '/einstellungen',
    answers({
      'POST /api/config/ticket_assignees/reset': () => ({
        status: 409,
        body: { detail: 'Der Wert wurde inzwischen geändert. Bitte die Seite neu laden.' },
      }),
    }),
    ADMIN,
  )
  await screen.findByLabelText('Zuständige für Tickets (mock-tickets)')
  const row = within(setting('Zuständige für Tickets (mock-tickets)'))
  expect(row.getByText(/von Testnutzer Leitung/)).toBeInTheDocument()
  await userEvent.click(row.getByRole('button', { name: 'Zurücksetzen auf leer' }))
  expect(sent).toContainEqual({ path: '/api/config/ticket_assignees/reset', body: { expected: 'Anna=a-1' } })
  expect(await row.findByRole('alert')).toHaveTextContent('inzwischen geändert')
  // The retention period has no start value to go back to.
  for (const label of [
    'Löschfrist abgeschlossener Vorgänge (Tage)',
    'Löschfrist alter Artikelstände und archivierter Artikel (Tage)',
    'Löschfrist dieses Verlaufs (Tage)',
  ]) {
    expect(within(setting(label)).queryByRole('button', { name: /Zurücksetzen/ })).not.toBeInTheDocument()
  }
})
