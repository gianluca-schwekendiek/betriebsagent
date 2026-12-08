import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { Approval, ChatMessage, Conversation } from '../api/client'
import { approval, changeApproval, renderApp } from '../test/app'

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
    model: null,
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
    waiting_approval: false,
    messages: [
      message({ kind: 'notice', text: 'Hier antwortet eine KI.' }),
      message({ role: 'user', kind: 'request', text: 'Der Drucker druckt nicht.' }),
      message({ kind: 'proposal', text: 'Mein Vorschlag: ein neues Ticket anlegen.', approval_id: 'a1' }),
    ],
    model: null,
    ...changes,
  }
}

const HAIKU = { id: 'eu.anthropic.claude-haiku-4-5-20251001-v1:0', label: 'Claude Haiku 4.5' }
const GPT_OSS = { id: 'openai.gpt-oss-120b-1:0', label: 'gpt-oss-120b' }
const MODELS = { choices: [HAIKU, GPT_OSS], defaults: { triage: HAIKU, support: HAIKU } }

it('says that an AI answers before the first message and opens the new conversation', async () => {
  const sent = renderApp('/chat', {
    'GET /api/conversations': () => ({ body: [] }),
    'POST /api/conversations': () => ({ status: 201, body: conversation() }),
    'GET /api/conversations/c1': () => ({ body: conversation() }),
  })
  expect(await screen.findByText(/Hier antwortet eine KI\. Sie sucht im Wissen/)).toBeInTheDocument()
  expect(await screen.findByText('Noch keine Chats.')).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Dein Anliegen'), 'Der Drucker druckt nicht.')
  await userEvent.click(screen.getByRole('button', { name: 'Senden' }))
  expect(await screen.findByRole('link', { name: 'Freigabe' })).toHaveAttribute('href', '/freigaben/a1')
  expect(sent).toHaveLength(1)
  expect(sent[0]?.body).toMatchObject({ text: 'Der Drucker druckt nicht.' })
})

it('shows the list of chats beside the open one and marks it', async () => {
  const other = { ...conversation({ id: 'c2', title: 'Rückgabe' }), messages: undefined, busy: undefined }
  renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation() }),
    'GET /api/conversations': () => ({ body: [conversation(), other] }),
  })
  const current = await screen.findByRole('link', { name: /^Drucker/ })
  expect(current).toHaveAttribute('aria-current', 'page')
  expect(screen.getByRole('link', { name: /^Rückgabe/ })).not.toHaveAttribute('aria-current')
  expect(screen.getByRole('link', { name: 'Neuer Chat' })).toHaveAttribute('href', '/chat')
  // The input stays at the bottom of the chat, named for screen readers.
  expect(screen.getByLabelText('Nachricht')).toBeInTheDocument()
})

it('marks chats where the AI still works or an approval waits', async () => {
  const summary = (id: string, title: string, busy: boolean, waiting: boolean) => ({
    id,
    channel: 'web',
    title,
    created_at: '2026-12-02T10:00:00Z',
    updated_at: '2026-12-02T10:01:00Z',
    busy,
    waiting_approval: waiting,
  })
  renderApp('/chat', {
    'GET /api/conversations': () => ({
      body: [summary('c1', 'Drucker', true, true), summary('c2', 'Rückgabe', false, true), summary('c3', 'Urlaub', false, false)],
    }),
  })
  // While the AI works, blue wins over an open approval.
  const busy = await screen.findByRole('link', { name: /^Drucker/ })
  expect(within(busy).getByRole('img', { name: 'Die KI arbeitet noch' })).toHaveClass('animate-pulse')
  expect(within(busy).queryByRole('img', { name: 'Wartet auf eine Freigabe' })).not.toBeInTheDocument()
  const waiting = screen.getByRole('link', { name: /^Rückgabe/ })
  expect(within(waiting).getByRole('img', { name: 'Wartet auf eine Freigabe' })).toHaveClass('bg-warn')
  expect(within(screen.getByRole('link', { name: /^Urlaub/ })).queryByRole('img')).not.toBeInTheDocument()
})

it('names the channel of every chat', async () => {
  const chats = (['web', 'slack', 'phone'] as const).map((channel, index) => ({
    id: `c${index}`,
    channel,
    title: `Chat ${channel}`,
    created_at: '2026-12-02T10:00:00Z',
    updated_at: '2026-12-02T10:01:00Z',
  }))
  renderApp('/chat', { 'GET /api/conversations': () => ({ body: chats }) })
  expect(await screen.findByText(/^Web, zuletzt/)).toBeInTheDocument()
  expect(screen.getByText(/^Slack, zuletzt/)).toBeInTheDocument()
  expect(screen.getByText(/^Telefon, zuletzt/)).toBeInTheDocument()
})

it('shows the messages as plain text with their sources', async () => {
  const html = '<img src=x onerror="alert(1)">'
  const answer = message({
    text: `Antwort ${html} [Q1]`,
    sources: [{ label: 'Q1', title: 'Kulanzregeln', heading: 'Gutschriften', source: 'files', external_id: null }],
  })
  renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation({ messages: [answer] }) }),
  })
  expect(await screen.findByText(`Antwort ${html} [Q1]`)).toBeInTheDocument()
  expect(document.querySelector('img')).toBeNull()
  expect(screen.getByText('Kulanzregeln')).toBeInTheDocument()
  expect(screen.getByText(/KI-Assistent/)).toBeInTheDocument()
  // A message from before decision 0048 has no document ID and therefore no link.
  expect(screen.queryByRole('link', { name: 'Kulanzregeln' })).not.toBeInTheDocument()
})

it('links each source to its document on the knowledge page', async () => {
  const answer = message({
    text: 'Bis 50 Euro [Q1]',
    sources: [
      {
        label: 'Q1',
        title: 'Kulanzregeln',
        heading: 'Gutschriften',
        source: 'files',
        external_id: 'support/kulanz regeln.pdf',
      },
    ],
  })
  renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation({ messages: [answer] }) }),
  })
  expect(await screen.findByRole('link', { name: 'Kulanzregeln' })).toHaveAttribute(
    'href',
    '/wissen/files/support/kulanz%20regeln.pdf',
  )
})

it('formats only the answers of the AI as Markdown', async () => {
  const own = message({ role: 'user', kind: 'request', text: 'Bitte **so** lassen' })
  const answer = message({ text: 'Bis **50 Euro netto** [Q1]' })
  renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation({ messages: [own, answer] }) }),
  })
  expect((await screen.findByText('50 Euro netto')).tagName).toBe('STRONG')
  expect(screen.getByText('Bitte **so** lassen')).toBeInTheDocument()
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

it('folds the list of chats away and keeps it folded in this browser', async () => {
  const answers = {
    'GET /api/conversations/c1': () => ({ body: conversation() }),
    'GET /api/conversations': () => ({ body: [conversation()] }),
  }
  renderApp('/chat/c1', answers)
  expect(await screen.findByRole('link', { name: /^Drucker/ })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Deine Chats ausblenden' }))
  expect(screen.queryByRole('link', { name: /^Drucker/ })).not.toBeInTheDocument()
  // A new chat stays one click away.
  expect(screen.getByRole('link', { name: 'Neuer Chat' })).toHaveAttribute('href', '/chat')

  cleanup()
  renderApp('/chat/c1', answers)
  const open = await screen.findByRole('button', { name: 'Deine Chats einblenden' })
  expect(open).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(open)
  expect(await screen.findByRole('link', { name: /^Drucker/ })).toBeInTheDocument()
})

it('sends with Enter; Shift+Enter starts a new line', async () => {
  const sent = renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation() }),
    'POST /api/conversations/c1/messages': () => ({ status: 201, body: conversation() }),
  })
  await userEvent.type(await screen.findByLabelText('Nachricht'), 'Erste Zeile{Shift>}{Enter}{/Shift}zweite{Enter}')
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0]?.body).toMatchObject({ text: 'Erste Zeile\nzweite' })
})

it('starts from the model of the chat, sends the choice and names the model of each answer', async () => {
  const answer = message({ text: 'Erledigt.', model: HAIKU.id })
  const sent = renderApp('/chat/c1', {
    'GET /api/models': () => ({ body: MODELS }),
    'GET /api/conversations/c1': () => ({ body: conversation({ messages: [answer], model: GPT_OSS.id }) }),
    'POST /api/conversations/c1/messages': () => ({ status: 201, body: conversation() }),
  })
  expect(await screen.findByText(/KI-Assistent · Claude Haiku 4\.5/)).toBeInTheDocument()
  const choice = await screen.findByLabelText('Modell')
  expect(choice).toHaveValue(GPT_OSS.id)
  expect(screen.getByRole('option', { name: 'Standard: Claude Haiku 4.5' })).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Nachricht'), 'Noch etwas')
  await userEvent.click(screen.getByRole('button', { name: 'Senden' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0]?.body).toMatchObject({ text: 'Noch etwas', model: GPT_OSS.id })

  await userEvent.selectOptions(choice, 'Standard: Claude Haiku 4.5')
  await userEvent.type(screen.getByLabelText('Nachricht'), 'Wieder normal')
  await userEvent.click(screen.getByRole('button', { name: 'Senden' }))
  await waitFor(() => expect(sent).toHaveLength(2))
  expect(sent[1]?.body).toMatchObject({ text: 'Wieder normal', model: null })
})

it('offers no model without a choice, for example with the test model', async () => {
  const sent = renderApp('/chat', {
    'GET /api/conversations': () => ({ body: [] }),
    'GET /api/models': () => ({
      body: { choices: [], defaults: { triage: { id: 'scripted', label: 'Testmodell' }, support: HAIKU } },
    }),
    'POST /api/conversations': () => ({ status: 201, body: conversation() }),
    'GET /api/conversations/c1': () => ({ body: conversation() }),
  })
  expect(await screen.findByText('Noch keine Chats.')).toBeInTheDocument()
  expect(screen.queryByLabelText('Modell')).not.toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Dein Anliegen'), 'Hallo')
  await userEvent.click(screen.getByRole('button', { name: 'Senden' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0]?.body).toMatchObject({ text: 'Hallo', model: null })
})

it('copies a message exactly as it is, hidden characters included', async () => {
  const user = userEvent.setup()
  const text = 'Bis **50 Euro**​ netto'
  renderApp('/chat/c1', {
    'GET /api/conversations/c1': () => ({ body: conversation({ messages: [message({ text })] }) }),
  })
  await user.click(await screen.findByRole('button', { name: 'Nachricht kopieren' }))
  expect(await navigator.clipboard.readText()).toBe(text)
  expect(await screen.findByRole('button', { name: 'Kopiert' })).toBeInTheDocument()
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
  expect(await screen.findByText('Noch keine Chats.')).toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Slack' })).not.toBeInTheDocument()
})

// ----- deciding in the chat -------------------------------------------------------------

const CHAT = '/chat/c1'
const CONVERSATION = 'GET /api/conversations/c1'
const APPROVAL = 'GET /api/approvals/a1'
const DECIDE = 'POST /api/approvals/a1/decision'

function renderChat(current: () => Approval, answers = {}) {
  // The same message IDs on every load, like the server.
  const chat = conversation()
  return renderApp(CHAT, {
    [CONVERSATION]: () => ({ body: chat }),
    [APPROVAL]: () => ({ body: current() }),
    ...answers,
  })
}

it.each([
  ['Freigeben', 'approve', 'approved', 'Freigegeben von Testnutzer Mitarbeiter'],
  ['Ablehnen', 'reject', 'rejected', 'Abgelehnt von Testnutzer Mitarbeiter'],
] as const)('sends one decision for a double click on %s in the chat', async (name, kind, status, label) => {
  let current = approval()
  const sent = renderChat(() => current, {
    [DECIDE]: () => {
      current = approval({ status, decided_by: 'Testnutzer Mitarbeiter', decided_at: '2026-12-02T10:05:00Z' })
      return { body: current }
    },
  })
  await userEvent.dblClick(await screen.findByRole('button', { name }))
  expect(await screen.findByText(new RegExp(label))).toBeInTheDocument()
  expect(sent).toEqual([{ path: '/api/approvals/a1/decision', body: { kind, fingerprint: 'f'.repeat(64) } }])
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
  // The way to the approval page stays for the details, now beside the decision (08.12.2026).
  const decided = screen.getByText(new RegExp(label))
  const link = screen.getByRole('link', { name: 'Freigabe' })
  expect(link).toHaveAttribute('href', '/freigaben/a1')
  expect(decided.parentElement).toContainElement(link)
  expect(screen.getAllByRole('link', { name: 'Freigabe' })).toHaveLength(1)
})

it('puts the way to the approval into the group of the decision, and a plain one under the result', async () => {
  const done = message({ kind: 'result', text: 'Erledigt: ein neues Ticket anlegen.', approval_id: 'a1' })
  const chat = conversation()
  renderApp(CHAT, {
    [CONVERSATION]: () => ({ body: { ...chat, messages: [...chat.messages, done] } }),
    [APPROVAL]: () => ({ body: approval() }),
  })
  const group = await screen.findByRole('group', { name: 'Entscheidung' })
  const [inGroup, plain] = screen.getAllByRole('link', { name: 'Freigabe' })
  expect(group).toContainElement(inGroup ?? null)
  // Not underlined: a quiet button like an entry of "Deine Chats".
  expect(plain).toHaveAttribute('href', '/freigaben/a1')
  expect(plain).not.toHaveClass('underline')
  expect(plain).toHaveClass('hover:bg-raised')
})

it('shows the values and the reason of the AI before the buttons', async () => {
  const html = '<img src=x onerror="alert(1)">'
  renderChat(() => approval({ reason: html }))
  // Small in the chat: the same look as the other buttons, but less prominent.
  for (const name of ['Freigeben', 'Ändern', 'Ablehnen']) {
    const button = await screen.findByRole('button', { name })
    expect(button).toHaveClass('text-xs')
    expect(button).not.toHaveClass('w-full')
  }
  expect(screen.getByText('Vorgeschlagene Werte')).toBeInTheDocument()
  expect(screen.getByText('Drucker defekt')).toBeInTheDocument()
  expect(screen.getByText('Begründung der KI (ungeprüft)')).toBeInTheDocument()
  expect(screen.getByText(html)).toBeInTheDocument()
  expect(document.querySelector('img')).toBeNull()
})

it('sends a changed comment from the chat', async () => {
  const comment = changeApproval({
    action: 'comment_ticket',
    proposed_args: { ticket_id: 'T-5001', text: 'Wir prüfen das.' },
    approved_args: null,
  })
  const sent = renderChat(() => comment, {
    [DECIDE]: () => ({ body: comment }),
    'GET /api/ticket-options': () => ({
      body: { ticket_system: 'mock-tickets', assignees: [], assignees_by_system: { 'mock-tickets': [] } },
    }),
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Ändern' }))
  const text = screen.getByLabelText('Kommentar')
  await userEvent.clear(text)
  await userEvent.type(text, 'Erledigt.')
  await userEvent.click(screen.getByRole('button', { name: 'Geänderte Werte freigeben' }))
  await waitFor(() =>
    expect(sent[0]?.body).toEqual({
      kind: 'change',
      fingerprint: 'f'.repeat(64),
      args: { ticket_id: 'T-5001', text: 'Erledigt.' },
    }),
  )
})

it('shows the error of the server, for example for an outdated proposal', async () => {
  renderChat(() => approval(), {
    [DECIDE]: () => ({ status: 409, body: { detail: 'Der Vorschlag hat sich geändert.' } }),
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Freigeben' }))
  expect(await screen.findByText('Der Vorschlag hat sich geändert.')).toBeInTheDocument()
})

it('offers no buttons without the right to decide', async () => {
  renderChat(() => approval({ can_decide: false }))
  expect(await screen.findByText('Mit deiner Rolle kannst du hier nicht entscheiden.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('shows only the link while the approval cannot be loaded', async () => {
  renderApp(CHAT, { [CONVERSATION]: () => ({ body: conversation() }) })
  expect(await screen.findByRole('link', { name: 'Freigabe' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})
