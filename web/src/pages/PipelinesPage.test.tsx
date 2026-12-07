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
