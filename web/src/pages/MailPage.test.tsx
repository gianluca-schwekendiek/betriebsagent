import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { MailEntry } from '../api/client'
import { caseDetail, changeApproval, renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

const QUESTION: MailEntry = {
  source: 'mails',
  external_id: 'M-8001',
  subject: 'Frage zur Lieferung',
  sender: 'kunde@beispiel.test',
  recipients: ['postfach@agent.beispiel.test'],
  cc: [],
  received: '2026-12-09',
  thread: 'M-8001',
  text: 'Wann kommt die Ware?',
}
const FOLLOW_UP: MailEntry = { ...QUESTION, external_id: 'M-8003', subject: 'Nachfrage', received: '2026-12-10' }
const CASE = caseDetail({ id: 'c9' })
const TEMPLATE = { id: 't1', title: 'Lieferverzug', text: 'Guten Tag {Name},\n\nIhre Bestellung kommt später.' }

function renderMail(answers = {}) {
  return renderApp('/mail', {
    'GET /api/mail/messages': () => ({ body: [FOLLOW_UP, QUESTION] }),
    'GET /api/mail/templates': () => ({ body: [TEMPLATE] }),
    'GET /api/approvals?scope=open': () => ({ body: [] }),
    'GET /api/approvals?scope=all': () => ({ body: [] }),
    ...answers,
  })
}

it('is in the menu and shows a mail with its conversation', async () => {
  renderMail()
  expect(await screen.findByRole('link', { name: /Mail/ })).toHaveAttribute('href', '/mail')
  await userEvent.click(await screen.findByRole('button', { name: /Frage zur Lieferung/ }))
  const mail = screen.getByRole('region', { name: 'Mail' })
  expect(within(mail).getByText('Wann kommt die Ware?')).toBeInTheDocument()
  expect(within(mail).getByText('(keine)')).toBeInTheDocument()
  expect(within(mail).getByText(/Nachfrage/)).toBeInTheDocument()
})

it('asks the agent for an answer to the chosen mail', async () => {
  const sent = renderMail({
    'POST /api/mail/messages/mails/M-8001/reply': () => ({ body: CASE }),
    'GET /api/cases/c9': () => ({ body: CASE }),
  })
  await userEvent.click(await screen.findByRole('button', { name: /Frage zur Lieferung/ }))
  await userEvent.click(screen.getByRole('button', { name: /Antwort entwerfen/ }))
  await waitFor(() => expect(sent.map((r) => r.path)).toContain('/api/mail/messages/mails/M-8001/reply'))
})

it('fills the form from a template and sends recipients as a list', async () => {
  const sent = renderMail({ 'POST /api/mail/new': () => ({ body: CASE }) })
  await userEvent.click(await screen.findByRole('button', { name: 'Neue Mail' }))
  await userEvent.type(screen.getByLabelText(/^An \(/), 'a@b.test, c@d.test')
  await userEvent.selectOptions(screen.getByLabelText('Vorlage'), 'Lieferverzug')
  expect(screen.getByLabelText('Betreff')).toHaveValue('Lieferverzug')
  expect(screen.getByLabelText('Text')).toHaveValue(TEMPLATE.text)
  await userEvent.click(screen.getByRole('button', { name: /Zur Freigabe vorlegen/ }))
  await waitFor(() =>
    expect(sent).toContainEqual({
      path: '/api/mail/new',
      body: { recipients: ['a@b.test', 'c@d.test'], cc: [], subject: 'Lieferverzug', text: TEMPLATE.text },
    }),
  )
})

it('lets the agent write a new mail from a short description', async () => {
  const sent = renderMail({ 'POST /api/mail/draft': () => ({ body: CASE }) })
  await userEvent.click(await screen.findByRole('button', { name: 'Neue Mail' }))
  await userEvent.click(screen.getByRole('button', { name: /Von der KI schreiben lassen/ }))
  await userEvent.type(screen.getByLabelText(/^An \(/), 'a@b.test')
  await userEvent.type(screen.getByLabelText('Worum geht es?'), 'Termin am Montag bestätigen')
  await userEvent.click(screen.getByRole('button', { name: /Entwurf anfordern/ }))
  await waitFor(() =>
    expect(sent).toContainEqual({
      path: '/api/mail/draft',
      body: { recipients: ['a@b.test'], wish: 'Termin am Montag bestätigen' },
    }),
  )
})

it('shows drafts that wait for a decision and mails that were sent', async () => {
  const text = ['Morgen.', 'Zeile 2', 'Zeile 3', 'Zeile 4', 'Zeile 5 steht auch da'].join('\n')
  const args = { recipients: ['kunde@beispiel.test'], cc: ['kopie@beispiel.test'], subject: 'Re: Frage', text, in_reply_to: 'M-8001' }
  const draft = changeApproval({ action: 'send_mail', proposed_args: args, approved_args: null })
  const done = changeApproval(
    { action: 'send_mail', proposed_args: { ...args, subject: 'Re: Alt' }, approved_args: null },
    {
      id: 'a2',
      status: 'approved',
      execution: {
        started_at: '2026-12-09T10:00:00Z',
        deadline_at: '2026-12-09T10:10:00Z',
        outcome: 'executed',
        outcome_code: 'ok',
        external_id: 'M-8002',
        finished_at: '2026-12-09T10:00:01Z',
        resolution: null,
        resolution_reason: null,
        resolved_by: null,
        resolved_at: null,
        late_outcome: null,
        late_external_id: null,
      },
    },
  )
  renderMail({
    'GET /api/approvals?scope=open': () => ({ body: [draft] }),
    'GET /api/approvals?scope=all': () => ({ body: [draft, done] }),
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Entwürfe' }))
  const drafts = await screen.findByRole('list', { name: 'Entwürfe' })
  // Whoever approves here sees every value, the copy recipients and the end of the text, too.
  expect(within(drafts).getAllByText('Re: Frage').length).toBeGreaterThan(0)
  expect(within(drafts).getByText('kunde@beispiel.test')).toBeInTheDocument()
  expect(within(drafts).getByText('kopie@beispiel.test')).toBeInTheDocument()
  expect(within(drafts).getByText(/Zeile 5 steht auch da/)).toBeInTheDocument()
  expect(drafts.querySelector('[class*="line-clamp"]')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Gesendet' }))
  const sent = await screen.findByRole('list', { name: 'Gesendet' })
  expect(within(sent).getByText('Re: Alt')).toBeInTheDocument()
  expect(within(sent).queryByText('Re: Frage')).not.toBeInTheDocument()
  expect(within(sent).getByText(/M-8002/)).toBeInTheDocument()
})

it('says when a mail got no proposal because its sender reached the daily limit', async () => {
  renderMail({
    'GET /api/mail/messages': () => ({ body: [{ ...QUESTION, sender_limit_reached: true }, FOLLOW_UP] }),
  })
  expect(await screen.findByText(/Tagesgrenze des Absenders erreicht/)).toBeInTheDocument()
  expect(screen.getAllByText(/Tagesgrenze des Absenders erreicht/)).toHaveLength(1)
})

const CONTACTS = { entries: [], history: [] }

it('shows contacts only to management in support', async () => {
  renderMail()
  await screen.findByRole('button', { name: 'Neue Mail' })
  expect(screen.queryByRole('button', { name: 'Kontakte' })).not.toBeInTheDocument()
})

it('adds a contact with the level own and a customer chosen from the CRM', async () => {
  const entry = {
    id: 'k1',
    pattern: 'anna@kunde.test',
    level: 'own',
    customer_id: 'K-1001',
    customer_name: 'Firma Beispiel',
    version: 1,
    changed_at: '2026-12-13T06:00:00Z',
    changed_by_name: 'Testnutzer Leitung',
  }
  const sent = renderApp(
    '/mail',
    {
      'GET /api/mail/messages': () => ({ body: [] }),
      'GET /api/approvals?scope=open': () => ({ body: [] }),
      'GET /api/approvals?scope=all': () => ({ body: [] }),
      'GET /api/contacts': () => ({ body: CONTACTS }),
      'GET /api/contacts/customers?q=Firma': () => ({ body: [{ id: 'K-1001', name: 'Firma Beispiel' }] }),
      'POST /api/contacts': () => ({
        body: { entries: [entry], history: [{ ...entry, id: 'h1', action: 'create', old_level: null, new_level: 'own', old_customer_id: null, new_customer_id: 'K-1001' }] },
      }),
    },
    { roles: ['management'], areas: ['support'] },
  )
  await userEvent.click(await screen.findByRole('button', { name: 'Kontakte' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Neuer Eintrag' }))
  await userEvent.type(screen.getByLabelText('Adresse oder Domain'), 'anna@kunde.test')
  await userEvent.click(screen.getByRole('button', { name: 'Eigene Vorgänge' }))
  const save = screen.getByRole('button', { name: 'Speichern' })
  expect(save).toBeDisabled()
  await userEvent.type(screen.getByLabelText('Kunde im CRM'), 'Firma')
  await userEvent.click(screen.getByRole('button', { name: /Suchen/ }))
  await userEvent.click(await screen.findByRole('button', { name: 'Firma Beispiel (K-1001)' }))
  await userEvent.click(save)
  await waitFor(() =>
    expect(sent).toContainEqual({
      path: '/api/contacts',
      body: { pattern: 'anna@kunde.test', level: 'own', customer_id: 'K-1001' },
    }),
  )
  const list = await screen.findByRole('list', { name: 'Kontakte' })
  expect(within(list).getByText(/Firma Beispiel \(K-1001\)/)).toBeInTheDocument()
  expect(screen.getByRole('region', { name: 'Verlauf' })).toHaveTextContent('anna@kunde.test angelegt: Eigene Vorgänge')
})
