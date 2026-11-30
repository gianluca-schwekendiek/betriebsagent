import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { Approval } from '../api/client'
import { approval, ARGS, execution, renderApp } from '../test/app'

const PATH = '/freigaben/a1'
const GET = 'GET /api/approvals/a1'
const DECIDE = 'POST /api/approvals/a1/decision'
const RESOLVE = 'POST /api/approvals/a1/resolution'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

function renderApproval(current: Approval, answers = {}) {
  return renderApp(PATH, { [GET]: () => ({ body: current }), ...answers })
}

const button = (name: string) => screen.findByRole('button', { name })

it('shows the whole action as plain text, with the reason marked as unchecked', async () => {
  const html = '<img src=x onerror="alert(1)"><b>fett</b>'
  const long = 'x'.repeat(5000)
  renderApproval(approval({ proposed_args: { ...ARGS, subject: html, description: long }, reason: html }))

  expect(await screen.findAllByText(html)).toHaveLength(2)
  expect(screen.getByText(long)).toBeInTheDocument()
  expect(document.querySelector('img, b')).toBeNull()
  expect(screen.getByText('Begründung der KI (ungeprüft)')).toBeInTheDocument()
  for (const text of ['mock-tickets', 'technical', 'hoch', '(kein Kontakt)', 'Testnutzer Mitarbeiter']) {
    expect(screen.getByText(text)).toBeInTheDocument()
  }
  expect(screen.getByText(/erzeugt eine KI/)).toBeInTheDocument()
})

it('makes hidden characters visible', async () => {
  const subject = `Rechnung${String.fromCodePoint(0x202e)}gnunhceR`
  renderApproval(approval({ proposed_args: { ...ARGS, subject } }))
  expect(await screen.findByText('[U+202E]')).toBeInTheDocument()
})

it.each([
  ['Freigeben', 'approve', 'approved', 'Freigegeben'],
  ['Ablehnen', 'reject', 'rejected', 'Abgelehnt'],
] as const)('sends one decision for a double click on %s', async (name, kind, status, label) => {
  let current = approval()
  const sent = renderApp(PATH, {
    [GET]: () => ({ body: current }),
    [DECIDE]: () => {
      current = approval({ status, decided_by: 'Testnutzer Leitung', decided_at: '2026-11-30T11:00:00Z' })
      return { body: current }
    },
  })
  await userEvent.dblClick(await button(name))
  expect(await screen.findByText(label)).toBeInTheDocument()
  expect(sent).toEqual([
    { path: '/api/approvals/a1/decision', body: { kind, fingerprint: 'f'.repeat(64) } },
  ])
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('sends all values of a change and shows them before', async () => {
  const sent = renderApproval(approval(), { [DECIDE]: () => ({ body: approval({ status: 'approved' }) }) })
  await userEvent.click(await button('Ändern'))
  const subject = screen.getByLabelText('Betreff')
  await userEvent.clear(subject)
  await userEvent.type(subject, 'Neuer Betreff')
  await userEvent.selectOptions(screen.getByLabelText('Dringlichkeit'), 'niedrig')
  await userEvent.type(screen.getByLabelText(/Kontakt/), 'K-1001')

  const preview = screen.getByText('Genau diese Werte werden freigegeben').parentElement as HTMLElement
  expect(within(preview).getByText('Neuer Betreff')).toBeInTheDocument()
  expect(within(preview).getByText('Betreff (geändert)')).toBeInTheDocument()
  expect(within(preview).getByText('Drucker defekt')).toBeInTheDocument()
  expect(within(preview).getByText('K-1001')).toBeInTheDocument()

  await userEvent.click(await button('Geänderte Werte freigeben'))
  const args = { ...ARGS, subject: 'Neuer Betreff', urgency: 'low', contact_id: 'K-1001' }
  await waitFor(() =>
    expect(sent[0]?.body).toEqual({ kind: 'change', fingerprint: 'f'.repeat(64), args }),
  )
})

it('keeps the values and the version on screen while editing', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  let current = approval()
  const sent = renderApp(PATH, {
    [GET]: () => ({ body: current }),
    [DECIDE]: () => ({ status: 409, body: { detail: 'Bitte die Seite neu laden.' } }),
  })
  await user.click(await button('Ändern'))
  await user.type(screen.getByLabelText('Betreff'), ' im Büro')
  current = approval({ fingerprint: 'e'.repeat(64), proposed_args: { ...ARGS, subject: 'Anderer Vorschlag' } })
  await vi.advanceTimersByTimeAsync(6000)
  expect(await screen.findByText('Anderer Vorschlag')).toBeInTheDocument()
  expect(screen.getByLabelText('Betreff')).toHaveValue('Drucker defekt im Büro')

  await user.click(await button('Geänderte Werte freigeben'))
  expect(await screen.findByText('Bitte die Seite neu laden.')).toBeInTheDocument()
  expect(sent[0]?.body).toMatchObject({ fingerprint: 'f'.repeat(64) })
})

it.each([
  [403, 'Keine Berechtigung.'],
  [409, 'Die Anfrage ist abgelaufen.'],
  [422, 'Ungültige Angaben: subject.'],
])('shows the server message for error %i and allows another try', async (status, detail) => {
  renderApproval(approval(), { [DECIDE]: () => ({ status, body: { detail } }) })
  await userEvent.click(await button('Freigeben'))
  expect(await screen.findByText(detail)).toBeInTheDocument()
  expect(await button('Freigeben')).toBeEnabled()
})

it('offers no decision without permission and shows a missing approval', async () => {
  renderApproval(approval({ can_decide: false }))
  expect(await screen.findByText(/kannst du hier nicht entscheiden/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()
})

it('shows a missing approval', async () => {
  renderApp(PATH, {})
  expect(await screen.findByText('Nicht gefunden.')).toBeInTheDocument()
})

it('asks for the ticket number only if the ticket was created', async () => {
  const unknown = approval({ status: 'approved', approved_args: ARGS, execution: execution() })
  const sent = renderApproval(unknown, { [RESOLVE]: () => ({ body: unknown }) })
  expect(await screen.findByLabelText('Ticketnummer')).toBeRequired()
  await userEvent.selectOptions(screen.getByLabelText('Was hast du gefunden?'), 'not_executed')
  expect(screen.queryByLabelText('Ticketnummer')).not.toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Wie hast du das geprüft?'), 'Im Mock gesucht')
  await userEvent.click(await button('Ergebnis eintragen'))
  await waitFor(() =>
    expect(sent).toEqual([
      {
        path: '/api/approvals/a1/resolution',
        body: { resolution: 'not_executed', reason: 'Im Mock gesucht', external_id: null },
      },
    ]),
  )
})

it('sends the ticket number that was found', async () => {
  const unknown = approval({ status: 'approved', approved_args: ARGS, execution: execution() })
  const sent = renderApproval(unknown, { [RESOLVE]: () => ({ body: unknown }) })
  await userEvent.type(await screen.findByLabelText('Ticketnummer'), 'T-9')
  await userEvent.type(screen.getByLabelText('Wie hast du das geprüft?'), 'Gefunden')
  await userEvent.click(await button('Ergebnis eintragen'))
  await waitFor(() =>
    expect(sent[0]?.body).toEqual({ resolution: 'executed', reason: 'Gefunden', external_id: 'T-9' }),
  )
})

it('shows a late result next to the resolution and nothing left to resolve', async () => {
  const late = execution({
    resolution: 'not_executed',
    resolution_reason: 'Nicht gefunden',
    resolved_by: 'Testnutzer Leitung',
    late_outcome: 'executed',
    late_external_id: 'T-9',
  })
  renderApproval(approval({ status: 'approved', approved_args: ARGS, execution: late }))
  expect(await screen.findByText('Geklärt von Testnutzer Leitung')).toBeInTheDocument()
  expect(screen.getByText(/Nach der Klärung kam noch ein Ergebnis/)).toBeInTheDocument()
  expect(screen.getByText('T-9')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Ergebnis eintragen' })).not.toBeInTheDocument()
})
