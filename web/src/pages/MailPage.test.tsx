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
  const args = { recipients: ['kunde@beispiel.test'], cc: [], subject: 'Re: Frage', text: 'Morgen.', in_reply_to: 'M-8001' }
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
  expect(within(drafts).getByText('Re: Frage')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Gesendet' }))
  const sent = await screen.findByRole('list', { name: 'Gesendet' })
  expect(within(sent).getByText('Re: Alt')).toBeInTheDocument()
  expect(within(sent).queryByText('Re: Frage')).not.toBeInTheDocument()
  expect(within(sent).getByText(/M-8002/)).toBeInTheDocument()
})
