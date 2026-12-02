import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { ChatMessage, Conversation } from '../api/client'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

function message(changes: Partial<ChatMessage>): ChatMessage {
  return {
    id: crypto.randomUUID(),
    role: 'agent',
    kind: 'answer',
    text: '',
    sources: [],
    case_id: null,
    approval_id: null,
    created_at: '2026-12-02T10:00:00Z',
    ...changes,
  }
}

function conversation(changes: Partial<Conversation> = {}): Conversation {
  return {
    id: 'c1',
    channel: 'web',
    title: 'Drucker',
    created_at: '2026-12-02T10:00:00Z',
    updated_at: '2026-12-02T10:01:00Z',
    busy: false,
    messages: [
      message({ kind: 'notice', text: 'Hier antwortet eine KI.' }),
      message({ role: 'user', kind: 'request', text: 'Der Drucker druckt nicht.' }),
      message({ kind: 'proposal', text: 'Mein Vorschlag: ein neues Ticket anlegen.', approval_id: 'a1' }),
    ],
    ...changes,
  }
}

it('says that an AI answers before the first message and opens the new conversation', async () => {
  const sent = renderApp('/chat', {
    'GET /api/conversations': () => ({ body: [] }),
    'POST /api/conversations': () => ({ status: 201, body: conversation() }),
    'GET /api/conversations/c1': () => ({ body: conversation() }),
  })
  expect(await screen.findByText(/Hier antwortet eine KI\. Sie sucht im Wissen/)).toBeInTheDocument()
  expect(await screen.findByText('Noch keine Unterhaltungen.')).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Dein Anliegen'), 'Der Drucker druckt nicht.')
  await userEvent.click(screen.getByRole('button', { name: 'Senden' }))
  expect(await screen.findByRole('link', { name: 'Zur Freigabe' })).toHaveAttribute('href', '/freigaben/a1')
  expect(sent).toHaveLength(1)
  expect(sent[0]?.body).toMatchObject({ text: 'Der Drucker druckt nicht.' })
})

it('shows the messages as plain text with their sources', async () => {
  const html = '<img src=x onerror="alert(1)">'
  const answer = message({
    text: `Antwort ${html} [Q1]`,
    sources: [{ label: 'Q1', title: 'Kulanzregeln', heading: 'Gutschriften', source: 'files' }],
  })
  renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation({ messages: [answer] }) }),
  })
  expect(await screen.findByText(`Antwort ${html} [Q1]`)).toBeInTheDocument()
  expect(document.querySelector('img')).toBeNull()
  expect(screen.getByText('Kulanzregeln')).toBeInTheDocument()
  expect(screen.getByText(/KI-Assistent/)).toBeInTheDocument()
})

it('waits while the AI is working', async () => {
  renderApp('/chat/c1', { 'GET /api/conversations/c1': () => ({ body: conversation({ busy: true }) }) })
  expect(await screen.findByRole('status')).toHaveTextContent('Die KI arbeitet')
  expect(screen.getByRole('button', { name: 'Senden' })).toBeDisabled()
})

it('sends the next message with its text', async () => {
  const sent = renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation() }),
    'POST /api/conversations/c1/messages': () => ({ status: 201, body: conversation() }),
  })
  await userEvent.type(await screen.findByLabelText('Nachricht'), 'T-5001')
  await userEvent.click(screen.getByRole('button', { name: 'Senden' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0]).toMatchObject({ path: '/api/conversations/c1/messages', body: { text: 'T-5001' } })
})
it('shows the error of the server, for example while the AI is still working', async () => {
  renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation() }),
    'POST /api/conversations/c1/messages': () => ({
      status: 409,
      body: { detail: 'Die KI arbeitet noch an deiner letzten Nachricht. Bitte kurz warten.' },
    }),
  })
  await userEvent.type(await screen.findByLabelText('Nachricht'), 'Noch etwas')
  await userEvent.click(screen.getByRole('button', { name: 'Senden' }))
  expect(await screen.findByText(/Bitte kurz warten/)).toBeInTheDocument()
})

it('shows nothing of a conversation of another person', async () => {
  renderApp('/chat/c2', {})
  expect(await screen.findByText('Nicht gefunden.')).toBeInTheDocument()
})

it('creates a one-time code to link the Slack account', async () => {
  const sent = renderApp('/chat', {
    'GET /api/conversations': () => ({ body: [] }),
    'GET /api/slack/link': () => ({ body: { enabled: true, linked: false, linked_at: null } }),
    'POST /api/slack/link-code': () => ({
      status: 201,
      body: { code: 'ABCD-EFGH', expires_at: '2026-12-02T10:10:00Z' },
    }),
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Code erzeugen' }))
  expect(await screen.findByText('verbinden ABCD-EFGH')).toBeInTheDocument()
  expect(sent).toEqual([{ path: '/api/slack/link-code', body: undefined }])
})

it('hides the Slack part while Slack is not set up', async () => {
  renderApp('/chat', {
    'GET /api/conversations': () => ({ body: [] }),
    'GET /api/slack/link': () => ({ body: { enabled: false, linked: false, linked_at: null } }),
  })
  expect(await screen.findByText('Noch keine Unterhaltungen.')).toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Slack' })).not.toBeInTheDocument()
})
