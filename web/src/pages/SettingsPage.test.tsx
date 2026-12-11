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
    info: {
      model_mode: 'live',
      region: 'eu-central-1',
      vertex_project: 'vertex-testprojekt',
      vertex_location: 'eu',
      models: { triage: 'eu.anthropic.claude-haiku', invoice: 'vertex:eu:claude-sonnet-5-5' },
      model_labels: { triage: 'Claude Haiku', invoice: 'Claude Sonnet 5.5 (Vertex)' },
    },
    open_approvals: { jira: 0, 'mock-tickets': 2 },
    usable_ticket_systems: ['jira', 'mock-tickets'],
    usable_systems: ['jira', 'mock-tickets', 'mock-crm', 'mock-erp', 'mock-accounting', 'mock-mail'],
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
  // The fixed values name the model, its ID is the tooltip.
  expect(screen.getByText('Claude Haiku')).toHaveAttribute('title', 'eu.anthropic.claude-haiku')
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

it('offers for each kind only the systems that are set up', async () => {
  const kinds = [
    entry('crm_system', 'mock-crm'),
    entry('erp_system', 'mock-erp'),
    entry('accounting_system', 'mock-accounting'),
    entry('mail_system', 'mock-mail'),
  ]
  renderApp(
    '/einstellungen',
    answers({
      'GET /api/config': () => ({
        body: page({
          entries: kinds,
          usable_systems: ['mock-crm', 'mock-erp', 'mock-accounting', 'mock-mail', 'lexware'],
        }),
      }),
    }),
    ADMIN,
  )
  // Decision 0055: like the ticket system, an unconnected system cannot be chosen.
  const crm = await screen.findByLabelText('CRM')
  expect(within(crm).getByRole('option', { name: 'hubspot (nicht angeschlossen)' })).toBeDisabled()
  expect(within(screen.getByLabelText('ERP')).getByRole('option', { name: 'erpnext (nicht angeschlossen)' })).toBeDisabled()
  expect(within(screen.getByLabelText('Buchhaltung')).getByRole('option', { name: 'lexware' })).toBeEnabled()
  expect(
    within(screen.getByLabelText('Postfach des Agenten')).getByRole('option', { name: 'gmail (nicht angeschlossen)' }),
  ).toBeDisabled()
})

it('asks before switching the accounting system, not before switching the CRM', async () => {
  const kinds = [entry('crm_system', 'mock-crm'), entry('accounting_system', 'mock-accounting')]
  const sent = renderApp(
    '/einstellungen',
    answers({
      'GET /api/config': () => ({
        body: page({
          entries: kinds,
          open_approvals: { 'mock-accounting': 1, lexware: 0 },
          usable_systems: ['mock-crm', 'hubspot', 'mock-accounting', 'lexware'],
        }),
      }),
      'POST /api/config/crm_system': () => ({ body: page({ entries: kinds }) }),
    }),
    ADMIN,
  )
  await userEvent.selectOptions(await screen.findByLabelText('Buchhaltung'), 'lexware')
  const accounting = within(setting('Buchhaltung'))
  // Open bookings stay with their system while it is set up (decision 0055).
  expect(accounting.getByText(/Offene Freigaben für mock-accounting: 1/)).toBeInTheDocument()
  expect(accounting.getByRole('button', { name: 'Speichern' })).toBeDisabled()
  // The CRM is only read: no approval waits for it.
  await userEvent.selectOptions(screen.getByLabelText('CRM'), 'hubspot')
  const crm = within(setting('CRM'))
  expect(crm.queryByLabelText('Wechsel bestätigen')).not.toBeInTheDocument()
  await userEvent.click(crm.getByRole('button', { name: 'Speichern' }))
  expect(sent).toContainEqual({ path: '/api/config/crm_system', body: { value: 'hubspot', expected: 'mock-crm' } })
})

it('shows the models of both providers and the Vertex project only for viewing', async () => {
  renderApp('/einstellungen', answers(), ADMIN)
  const view = (await screen.findByText('Nur zur Ansicht')).closest('section') as HTMLElement
  expect(within(view).getByText('live')).toBeInTheDocument()
  expect(within(view).getByText('eu-central-1')).toBeInTheDocument()
  expect(within(view).getByText('vertex-testprojekt')).toBeInTheDocument()
  expect(within(view).getByText('eu')).toBeInTheDocument()
  // The name, with the ID as a tooltip.
  expect(within(view).getByText('Claude Sonnet 5.5 (Vertex)')).toHaveAttribute('title', 'vertex:eu:claude-sonnet-5-5')
  expect(within(view).queryByText('vertex:eu:claude-sonnet-5-5')).not.toBeInTheDocument()
  expect(within(view).queryByRole('textbox')).not.toBeInTheDocument()
})

it('puts the info icon right after the title of a setting', async () => {
  renderApp('/einstellungen', answers(), ADMIN)
  await screen.findByLabelText('Tagesgrenze der Modellkosten (USD)')
  const item = setting('Tagesgrenze der Modellkosten (USD)')
  const title = within(item).getByText('Tagesgrenze der Modellkosten (USD)')
  const info = within(item).getByTitle('Mehr dazu')
  // In the same line as the title, before the field.
  expect(title.parentElement).toBe(info.closest('details')?.parentElement)
  expect(within(item).getByRole('button', { name: 'Speichern' })).toBeInTheDocument()
})

it('shows the newest 20 changes and loads more on request', async () => {
  const many: ConfigChange[] = Array.from({ length: 25 }, (_, index) => ({
    id: `h${String(index)}`,
    key: 'chat_history_messages',
    action: 'set',
    old_value: String(index),
    new_value: String(index + 1),
    changed_at: '2026-12-06T10:00:00Z',
    changed_by_name: null,
  }))
  renderApp('/einstellungen', answers({ 'GET /api/config/history': () => ({ body: many }) }), ADMIN)
  const more = await screen.findByRole('button', { name: 'Mehr laden (5 weitere)' })
  expect(screen.getAllByText(/geändert von \d+ auf/)).toHaveLength(20)
  await userEvent.click(more)
  expect(screen.getAllByText(/geändert von \d+ auf/)).toHaveLength(25)
  expect(screen.queryByRole('button', { name: /Mehr laden/ })).not.toBeInTheDocument()
})

it('says when no Vertex project is set', async () => {
  const info = { ...page().info, vertex_project: '' }
  renderApp('/einstellungen', answers({ 'GET /api/config': () => ({ body: page({ info }) }) }), ADMIN)
  const view = (await screen.findByText('Nur zur Ansicht')).closest('section') as HTMLElement
  expect(within(view).getByText('nicht gesetzt')).toBeInTheDocument()
})
