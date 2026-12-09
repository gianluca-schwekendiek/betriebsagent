import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { Connection, ConnectionTemplate } from '../api/client'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

const ADMIN = { roles: ['admin'], areas: ['support'] }
const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }

function jira(changes: Partial<ConnectionTemplate> = {}): ConnectionTemplate {
  return {
    system: 'jira',
    label: 'Jira Cloud',
    site_label: 'Adresse',
    site_hint: 'https://<name>.atlassian.net ohne Schrägstrich am Ende',
    fields: [
      { name: 'email', label: 'E-Mail des Atlassian-Kontos', secret: false },
      { name: 'api_token', label: 'API-Token', secret: true },
    ],
    unavailable: null,
    may_connect: true,
    oauth: false,
    site_options: [],
    ...changes,
  }
}

const CONNECTED: Connection = {
  system: 'jira',
  site: 'https://beispiel.atlassian.net',
  status: 'connected',
  code: null,
  changed_at: '2026-12-07T06:00:00Z',
}

it('lets an admin connect a system and never keeps the token in the form', async () => {
  let connections: Connection[] = []
  const sent = renderApp(
    '/pipelines',
    {
      'GET /api/pipelines/templates': () => ({ body: [jira()] }),
      'GET /api/pipelines/connections': () => ({ body: connections }),
      'POST /api/pipelines/connections': () => {
        connections = [CONNECTED]
        return { body: CONNECTED }
      },
    },
    ADMIN,
  )
  const form = await screen.findByRole('form', { name: 'System anschließen' })
  await userEvent.type(within(form).getByLabelText('Adresse'), 'https://beispiel.atlassian.net')
  await userEvent.type(within(form).getByLabelText('E-Mail des Atlassian-Kontos'), 'admin@beispiel.test')
  const token = within(form).getByLabelText('API-Token')
  expect(token).toHaveAttribute('type', 'password')
  await userEvent.type(token, 'geheim')
  await userEvent.click(within(form).getByRole('button', { name: 'Anschließen' }))
  expect(await screen.findByRole('img', { name: 'angeschlossen' })).toBeInTheDocument()
  expect(sent).toEqual([
    {
      path: '/api/pipelines/connections',
      body: {
        system: 'jira',
        site: 'https://beispiel.atlassian.net',
        values: { email: 'admin@beispiel.test', api_token: 'geheim' },
      },
    },
  ])
  // After sending, the form forgets the credentials.
  await waitFor(() => expect(within(form).getByLabelText('API-Token')).toHaveValue(''))
  // An admin without management sees no pipeline calls (decision 0040).
  expect(screen.queryByRole('heading', { name: 'Pipelines' })).not.toBeInTheDocument()
})

it('shows management the connections without the form or the button to disconnect', async () => {
  renderApp(
    '/pipelines',
    {
      'GET /api/pipelines/templates': () => ({ body: [jira({ may_connect: false })] }),
      'GET /api/pipelines/connections': () => ({ body: [{ ...CONNECTED, status: 'failed', code: 'test_failed' }] }),
      'GET /api/pipelines': () => ({ body: [] }),
    },
    MANAGEMENT,
  )
  expect(await screen.findByRole('img', { name: 'gestört' })).toBeInTheDocument()
  expect(screen.getByText(/Testabruf fehlgeschlagen/)).toBeInTheDocument()
  expect(screen.queryByRole('form', { name: 'System anschließen' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Trennen' })).not.toBeInTheDocument()
  expect(await screen.findByRole('heading', { name: 'Pipelines' })).toBeInTheDocument()
})

it('asks before it disconnects and says why Jira from .env is not offered', async () => {
  let connections: Connection[] = [CONNECTED]
  const sent = renderApp(
    '/pipelines',
    {
      'GET /api/pipelines/templates': () => ({
        body: [jira({ may_connect: false, unavailable: 'Jira ist schon über JIRA_SITE_URL in der .env angebunden.' })],
      }),
      'GET /api/pipelines/connections': () => ({ body: connections }),
      'DELETE /api/pipelines/connections/jira': () => {
        connections = [{ ...CONNECTED, status: 'disconnected' }]
        return { body: connections[0] }
      },
    },
    ADMIN,
  )
  expect(await screen.findByText(/über JIRA_SITE_URL in der .env angebunden/)).toBeInTheDocument()
  await userEvent.click(await screen.findByRole('button', { name: 'Trennen' }))
  expect(sent).toEqual([])
  await userEvent.click(screen.getByRole('button', { name: 'Ja, trennen' }))
  expect(await screen.findByRole('img', { name: 'getrennt' })).toBeInTheDocument()
  expect(sent).toEqual([{ path: '/api/pipelines/connections/jira', body: undefined }])
})

const GMAIL: ConnectionTemplate = {
  system: 'gmail',
  label: 'Gmail',
  site_label: 'Adresse',
  site_hint: 'genau https://gmail.googleapis.com',
  fields: [],
  unavailable: null,
  may_connect: true,
  oauth: true,
  site_options: [],
}

it('connects Gmail through Google and says how the sign-in ended', async () => {
  const assign = vi.fn()
  const { href, origin, protocol, host, hostname, port, pathname } = window.location
  vi.stubGlobal('location', { href, origin, protocol, host, hostname, port, pathname, search: '', hash: '', assign })
  const sent = renderApp(
    '/pipelines',
    {
      'GET /api/pipelines/templates': () => ({ body: [GMAIL] }),
      'POST /api/pipelines/oauth/google/start': () => ({ body: { url: 'https://accounts.google.com/o/oauth2/v2/auth?x=1' } }),
    },
    ADMIN,
  )
  const form = await screen.findByRole('form', { name: 'System anschließen' })
  // No address and no secret: the sign-in happens at Google.
  expect(within(form).queryByLabelText('Adresse')).not.toBeInTheDocument()
  expect(within(form).queryByRole('button', { name: 'Anschließen' })).not.toBeInTheDocument()
  await userEvent.click(within(form).getByRole('button', { name: 'Mit Google verbinden' }))
  await waitFor(() => expect(assign).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/v2/auth?x=1'))
  expect(sent).toEqual([{ path: '/api/pipelines/oauth/google/start', body: undefined }])
})

it.each([
  [{ ...CONNECTED, system: 'gmail', site: 'https://gmail.googleapis.com' }, 'Gmail ist verbunden.'],
  [{ ...CONNECTED, system: 'gmail', status: 'failed', code: 'no_refresh_token' }, 'Google hat kein Refresh-Token'],
] as [Connection, string][])('finishes the sign-in once with code and state: %#', async (answer, text) => {
  const sent = renderApp(
    '/pipelines?gmail_state=s1&gmail_code=c%2F1',
    {
      'GET /api/pipelines/templates': () => ({ body: [GMAIL] }),
      'POST /api/pipelines/oauth/google/finish': () => ({ body: answer }),
    },
    ADMIN,
  )
  expect(await screen.findByText(new RegExp(text))).toBeInTheDocument()
  expect(sent).toEqual([{ path: '/api/pipelines/oauth/google/finish', body: { state: 's1', code: 'c/1' } }])
})

it('says when the sign-in was cancelled or refused', async () => {
  renderApp('/pipelines?gmail=denied', { 'GET /api/pipelines/templates': () => ({ body: [GMAIL] }) }, ADMIN)
  expect(await screen.findByText('Die Anmeldung bei Google wurde abgebrochen.')).toBeInTheDocument()
})

it('shows why the server refused to finish the sign-in', async () => {
  renderApp(
    '/pipelines?gmail_state=alt&gmail_code=c',
    {
      'GET /api/pipelines/templates': () => ({ body: [GMAIL] }),
      'POST /api/pipelines/oauth/google/finish': () => ({
        status: 409,
        body: { detail: 'Die Anmeldung ist abgelaufen, schon verwendet oder von einem anderen Konto gestartet.' },
      }),
    },
    ADMIN,
  )
  expect(await screen.findByText(/abgelaufen, schon verwendet/)).toBeInTheDocument()
})

const IMAP: ConnectionTemplate = {
  system: 'imap',
  label: 'Postfach über IMAP/SMTP',
  site_label: 'Anbieter',
  site_hint: 'GMX, WEB.DE, IONOS oder STRATO',
  fields: [
    { name: 'user', label: 'E-Mail-Adresse des Postfachs', secret: false },
    { name: 'password', label: 'Passwort oder App-Passwort', secret: true },
  ],
  unavailable: null,
  may_connect: true,
  oauth: false,
  site_options: [
    { site: 'http://mail-bridge:8300/gmx', label: 'GMX' },
    { site: 'http://mail-bridge:8300/webde', label: 'WEB.DE' },
  ],
}

it('connects a mailbox over IMAP with a chosen provider and shows it by name (decision 0061)', async () => {
  let connections: Connection[] = []
  const sent = renderApp(
    '/pipelines',
    {
      'GET /api/pipelines/templates': () => ({ body: [IMAP] }),
      'GET /api/pipelines/connections': () => ({ body: connections }),
      'POST /api/pipelines/connections': () => {
        connections = [{ ...CONNECTED, system: 'imap', site: 'http://mail-bridge:8300/webde' }]
        return { body: connections[0] }
      },
    },
    ADMIN,
  )
  const form = await screen.findByRole('form', { name: 'System anschließen' })
  const provider = within(form).getByLabelText('Anbieter')
  expect(provider).toHaveValue('http://mail-bridge:8300/gmx')
  await userEvent.selectOptions(provider, 'WEB.DE')
  await userEvent.type(within(form).getByLabelText('E-Mail-Adresse des Postfachs'), 'agent@web.de')
  await userEvent.type(within(form).getByLabelText('Passwort oder App-Passwort'), 'geheim')
  await userEvent.click(within(form).getByRole('button', { name: 'Anschließen' }))
  expect(await screen.findByRole('img', { name: 'angeschlossen' })).toBeInTheDocument()
  expect(screen.getByText('WEB.DE', { selector: 'p' })).toBeInTheDocument()
  expect(sent).toEqual([
    {
      path: '/api/pipelines/connections',
      body: {
        system: 'imap',
        site: 'http://mail-bridge:8300/webde',
        values: { user: 'agent@web.de', password: 'geheim' },
      },
    },
  ])
})
