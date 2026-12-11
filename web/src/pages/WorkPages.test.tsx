import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { CaseEvent } from '../api/client'
import { approval, caseDetail, execution, renderApp } from '../test/app'
import { PAUSE_MS } from '../work/activity'
import { POLL_MS } from '../work/queries'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

function event(changes: Partial<CaseEvent>): CaseEvent {
  return {
    id: 'e1',
    kind: 'case.created',
    actor: 'system',
    actor_name: null,
    code: null,
    tool: null,
    model: null,
    duration_ms: null,
    input_tokens: null,
    output_tokens: null,
    cost_usd: null,
    created_at: '2026-11-30T10:00:00Z',
    ...changes,
  }
}

it('lists open approvals, updates them regularly and can show all', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  let open = [approval()]
  const unknown = approval({ id: 'a2', status: 'approved', execution: execution() })
  renderApp('/freigaben', {
    'GET /api/approvals?scope=open': () => ({ body: open }),
    'GET /api/approvals?scope=all': () => ({ body: [unknown] }),
  })
  const link = await screen.findByRole('link', { name: 'Drucker defekt' })
  expect(link).toHaveAttribute('href', '/freigaben/a1')
  // The state is an icon; its text is the name and the tooltip (decision 0051).
  expect(screen.getByRole('img', { name: 'Wartet auf Entscheidung' })).toHaveAttribute('title', 'Wartet auf Entscheidung')

  open = []
  await vi.advanceTimersByTimeAsync(6000)
  expect(await screen.findByText('Keine Freigaben vorhanden.')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Alle' }))
  // One group: the chosen view is pressed (decision 0051).
  expect(within(screen.getByRole('group', { name: 'Anzeigen' })).getByRole('button', { name: 'Alle' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  expect(await screen.findByRole('img', { name: 'Unklar' })).toHaveClass('text-err')
})

it('decides in the list only after the card shows all values', async () => {
  const sent = renderApp('/freigaben', {
    'GET /api/approvals?scope=open': () => ({ body: [approval()] }),
    'POST /api/approvals/a1/decision': () => ({ body: approval({ status: 'approved' }) }),
  })
  await screen.findByRole('link', { name: 'Drucker defekt' })
  expect(screen.queryByRole('button', { name: 'Freigeben' })).not.toBeInTheDocument()

  const open = screen.getByRole('button', { name: 'Alle Werte zeigen' })
  await userEvent.click(open)
  expect(open).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByText('Der Drucker druckt nicht.')).toBeInTheDocument()
  // Changing the values happens on the approval page.
  expect(screen.getByRole('link', { name: 'Werte ändern' })).toHaveAttribute('href', '/freigaben/a1')
  await userEvent.click(screen.getByRole('button', { name: 'Freigeben' }))
  expect(sent).toContainEqual({
    path: '/api/approvals/a1/decision',
    body: { kind: 'approve', fingerprint: 'f'.repeat(64) },
  })
})

it('sends a request once, also after a failed attempt', async () => {
  let attempts = 0
  const sent = renderApp('/vorgaenge', {
    'GET /api/cases': () => ({ body: [] }),
    'GET /api/cases/c1': () => ({ body: caseDetail() }),
    'POST /api/cases': () => {
      attempts += 1
      if (attempts === 1) return { status: 503, body: { detail: 'Gerade nicht erreichbar.' } }
      return { status: 201, body: caseDetail() }
    },
  })
  expect(await screen.findByText(/Ein KI-Assistent bearbeitet die Anfrage/)).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Anfrage'), 'Der Drucker druckt nicht.')
  const submit = screen.getByRole('button', { name: 'Anfrage senden' })
  await userEvent.click(submit)
  expect(await screen.findByText('Gerade nicht erreichbar.')).toBeInTheDocument()
  await userEvent.dblClick(submit)

  expect(await screen.findByText(/fest programmiertes Testmodell/)).toBeInTheDocument()
  expect(sent).toHaveLength(2)
  expect(sent[1]).toEqual(sent[0])
  expect(sent[0]?.body).toMatchObject({ text: 'Der Drucker druckt nicht.' })
})

it('uses a new request ID for a changed text', async () => {
  const sent = renderApp('/vorgaenge', {
    'GET /api/cases': () => ({ body: [] }),
    'POST /api/cases': () => ({ status: 503, body: { detail: 'Gerade nicht erreichbar.' } }),
  })
  const submit = await screen.findByRole('button', { name: 'Anfrage senden' })
  for (const text of ['Erster Text', ' und mehr']) {
    await userEvent.type(screen.getByLabelText('Anfrage'), text)
    await userEvent.click(submit)
    await waitFor(() => expect(submit).toBeEnabled())
  }
  expect(sent).toHaveLength(2)
  const [first, second] = sent.map((request) => (request.body as { request_id: string }).request_id)
  expect(first).not.toBe(second)
})

it('lists the cases beside a new test request and sends the chosen model', async () => {
  const haiku = { id: 'eu.anthropic.claude-haiku-4-5-20251001-v1:0', label: 'Claude Haiku 4.5' }
  const gptOss = { id: 'openai.gpt-oss-120b-1:0', label: 'gpt-oss-120b' }
  const sent = renderApp('/vorgaenge', {
    'GET /api/cases': () => ({ body: [caseDetail({ title: 'Drucker defekt' })] }),
    'GET /api/models': () => ({ body: { choices: [haiku, gptOss], defaults: { triage: haiku, support: haiku } } }),
    'POST /api/cases': () => ({ status: 201, body: caseDetail() }),
    'GET /api/cases/c1': () => ({ body: caseDetail() }),
  })
  expect(await screen.findByRole('link', { name: 'Drucker defekt' })).toHaveAttribute('href', '/vorgaenge/c1')
  expect(screen.getByRole('complementary', { name: 'Vorgänge' })).toBeInTheDocument()
  await userEvent.selectOptions(await screen.findByLabelText('Modell'), 'gpt-oss-120b')
  await userEvent.type(screen.getByLabelText('Anfrage'), 'Wie lange dauert eine Lieferung?{Enter}')
  // The new case opens as before, with the list beside it.
  expect(await screen.findByText(/fest programmiertes Testmodell/)).toBeInTheDocument()
  expect(sent[0]?.body).toMatchObject({ text: 'Wie lange dauert eine Lieferung?', model: gptOss.id })
  expect(screen.getByRole('link', { name: 'Drucker defekt' })).toHaveAttribute('aria-current', 'page')
})

it('shows request, answer and the complete history as plain text', async () => {
  const html = '<script>alert(1)</script>'
  renderApp('/vorgaenge/c1', {
    'GET /api/cases/c1': () => ({
      body: caseDetail({
        status: 'completed',
        code: 'answered',
        model: 'eu.anthropic.claude-haiku-5-5',
        request_text: html,
        answer_text: 'Das weiß ich nicht.',
        approvals: [approval()],
        events: [
          event({ id: 'e1', actor: 'user', actor_name: 'Testnutzer Mitarbeiter' }),
          event({
            id: 'e2',
            kind: 'model.called',
            actor: 'agent',
            code: 'ok',
            model: 'eu.anthropic.claude-haiku-5-5',
            duration_ms: 1200,
            input_tokens: 900,
            output_tokens: 80,
            cost_usd: '0.000143',
          }),
          event({ id: 'e3', kind: 'model.called', actor: 'agent', code: 'model_api_error' }),
          event({ id: 'e4', kind: 'future.kind' }),
        ],
      }),
    }),
  })
  expect(await screen.findByText(html)).toBeInTheDocument()
  expect(document.querySelector('script')).toBeNull()
  expect(screen.getByText('Das weiß ich nicht.')).toBeInTheDocument()
  expect(screen.queryByText(/fest programmiertes Testmodell/)).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: /Drucker defekt/ })).toHaveAttribute('href', '/freigaben/a1')

  const items = screen.getAllByRole('listitem').map((item) => item.textContent)
  expect(items).toHaveLength(4)
  expect(items[0]).toContain('Testnutzer Mitarbeiter')
  // German numbers and two significant digits, so a small amount does not read as zero.
  expect(items[1]).toContain('1200 ms · Tokens 900 / 80 · geschätzt 0,00014\u00a0$')
  expect(items[1]).not.toContain('Code ok')
  // Codes in words; an unknown one would stay as it is.
  expect(items[2]).toContain('Fehler beim Modell')
  expect(items[2]).not.toContain('model_api_error')
  expect(items[2]).toContain('Tokens unbekannt / unbekannt · Kosten unbekannt')
  expect(screen.getByText(/Abgeschlossen \(beantwortet\)/)).toBeInTheDocument()
  expect(items[3]).toContain('future.kind')
})

const PAGES = [
  { path: '/freigaben', source: 'GET /api/approvals?scope=open', body: [approval()] },
  { path: '/freigaben/a1', source: 'GET /api/approvals/a1', body: approval() },
  { path: '/vorgaenge', source: 'GET /api/cases', body: [caseDetail({ title: 'Drucker defekt' })] },
  { path: '/vorgaenge/c1', source: 'GET /api/cases/c1', body: caseDetail({ request_text: 'Drucker defekt' }) },
]

it.each(PAGES.flatMap((page) => [403, 404].map((status) => ({ ...page, status }))))(
  'hides earlier data on $path after $status, but keeps it after a server error',
  async ({ path, source, body, status }) => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let answer: { status?: number; body: unknown } = { body }
    renderApp(path, { [source]: () => answer })
    expect((await screen.findAllByText('Drucker defekt')).length).toBeGreaterThan(0)

    answer = { status: 503, body: { detail: 'Gerade nicht erreichbar.' } }
    await vi.advanceTimersByTimeAsync(6000)
    expect(await screen.findByText(/Gerade nicht erreichbar/)).toBeInTheDocument()
    expect(screen.getAllByText('Drucker defekt').length).toBeGreaterThan(0)

    answer = { status, body: { detail: 'Kein Zugriff.' } }
    await vi.advanceTimersByTimeAsync(6000)
    expect(await screen.findByText('Kein Zugriff.')).toBeInTheDocument()
    expect(screen.queryByText('Drucker defekt')).not.toBeInTheDocument()
  },
)

it.each(PAGES)('leads to the login page if the session ends on $path', async ({ path, source, body }) => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let signedIn = true
  const session = { stage: 'authenticated', csrf_token: 'csrf', user: null }
  renderApp(path, {
    'GET /api/auth/session': () => ({
      body: signedIn ? session : { stage: 'anonymous', csrf_token: null, user: null },
    }),
    [source]: () => (signedIn ? { body } : { status: 401, body: { detail: 'Nicht angemeldet.' } }),
  })
  expect((await screen.findAllByText('Drucker defekt')).length).toBeGreaterThan(0)
  signedIn = false
  await vi.advanceTimersByTimeAsync(6000)
  expect(await screen.findByLabelText('Passwort')).toBeInTheDocument()
  expect(screen.queryByText('Drucker defekt')).not.toBeInTheDocument()
})

it.each(PAGES)('only asks for new data on $path as long as there is input', async ({ path, source, body }) => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let requests = 0
  renderApp(path, {
    [source]: () => {
      requests += 1
      return { body }
    },
  })
  expect((await screen.findAllByText('Drucker defekt')).length).toBeGreaterThan(0)
  await vi.advanceTimersByTimeAsync(PAUSE_MS - 2 * POLL_MS)
  fireEvent.keyDown(document.body)
  const withInput = requests
  await vi.advanceTimersByTimeAsync(PAUSE_MS - 2 * POLL_MS)
  expect(requests).toBeGreaterThan(withInput + 10)

  await vi.advanceTimersByTimeAsync(4 * POLL_MS)
  const paused = requests
  // As long as the idle timeout of the session.
  await vi.advanceTimersByTimeAsync(30 * 60 * 1000)
  expect(requests).toBe(paused)
  expect(screen.getAllByText('Drucker defekt').length).toBeGreaterThan(0)

  fireEvent.pointerDown(document.body)
  await waitFor(() => expect(requests).toBe(paused + 1))
  await vi.advanceTimersByTimeAsync(3 * POLL_MS)
  expect(requests).toBeGreaterThan(paused + 1)
})

it('lists the cited knowledge sources with their labels as plain text', async () => {
  const html = '<b>Abschnitt</b>'
  renderApp('/vorgaenge/c1', {
    'GET /api/cases/c1': () => ({
      body: caseDetail({
        status: 'completed',
        code: 'answered',
        answer_text: 'Vierzehn Tage [Q2].',
        answer_sources: [
          {
            label: 'Q2',
            source: 'files',
            external_id: 'oeffentlich/rueckgabe-und-reklamation.md',
            title: 'rueckgabe und reklamation',
            heading: html,
          },
        ],
      }),
    }),
  })
  expect(await screen.findByText('Vierzehn Tage [Q2].')).toBeInTheDocument()
  const source = screen.getByText(/oeffentlich\/rueckgabe-und-reklamation\.md/).closest('li')
  expect(source?.textContent).toBe(`[Q2] ${html} (oeffentlich/rueckgabe-und-reklamation.md)`)
  expect(within(source as HTMLElement).getByRole('link')).toHaveAttribute(
    'href',
    '/wissen/files/oeffentlich/rueckgabe-und-reklamation.md',
  )
  expect(document.querySelector('b')).toBeNull()
})

it('says when an answer cites no source', async () => {
  renderApp('/vorgaenge/c1', {
    'GET /api/cases/c1': () => ({
      body: caseDetail({ status: 'completed', code: 'answered', answer_text: 'Das weiß ich nicht.' }),
    }),
  })
  expect(await screen.findByText(/Keine Quelle genannt/)).toBeInTheDocument()
})

it('keeps no data in memory after leaving a page', async () => {
  let available = true
  renderApp('/vorgaenge/c1', {
    'GET /api/cases': () => ({ body: [caseDetail({ title: 'Zum Vorgang' })] }),
    'GET /api/cases/c1': () =>
      available
        ? { body: caseDetail({ request_text: 'Text der Anfrage' }) }
        : { status: 503, body: { detail: 'Gerade nicht erreichbar.' } },
  })
  expect(await screen.findByText('Text der Anfrage')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('link', { name: 'Vorgänge' }))
  const link = await screen.findByRole('link', { name: 'Zum Vorgang' })
  available = false
  await userEvent.click(link)
  // With old data, the page would say "Nicht aktuell: …" instead.
  expect(await screen.findByText('Gerade nicht erreichbar.')).toBeInTheDocument()
  expect(screen.queryByText('Text der Anfrage')).not.toBeInTheDocument()
})

it('has a navigation for signed-in users and keeps the AI notice', async () => {
  renderApp('/', {})
  const navigation = await screen.findByRole('navigation', { name: 'Hauptnavigation' })
  // Knowledge is for everyone by their rights (decision 0047).
  expect(navigation).toHaveTextContent(/^StartChatsFreigabenVorgängeWissenMail$/)
  expect(screen.getByText(/erzeugt eine KI/)).toBeInTheDocument()
})

it('shows invoices in the navigation only for the finance area', async () => {
  renderApp('/', {}, { roles: ['accounting'], areas: ['finance'] })
  const navigation = await screen.findByRole('navigation', { name: 'Hauptnavigation' })
  expect(navigation).toHaveTextContent(/^StartChatsFreigabenVorgängeWissenMailRechnungen$/)
})

it('offers only a new chat on the start page; everything else is in the navigation', async () => {
  renderApp('/', {})
  const main = await screen.findByRole('main')
  const link = await within(main).findByRole('link', { name: 'Neuer Chat' })
  expect(link).toHaveAttribute('href', '/chat')
  expect(within(main).getAllByRole('link')).toEqual([link])
  for (const text of ['Freigaben prüfen', 'Testanfrage senden und Vorgänge ansehen', 'Mit der KI chatten']) {
    expect(screen.queryByText(text)).toBeNull()
  }
})

it('shows the answer formatted like in the chat, raw HTML as text', async () => {
  renderApp('/vorgaenge/c1', {
    'GET /api/cases/c1': () => ({
      body: caseDetail({
        status: 'completed',
        code: 'answered',
        answer_text: '**Vierzehn Tage** ab Lieferung.\n\n- erstens\n- zweitens <i>kursiv</i>',
      }),
    }),
  })
  const bold = await screen.findByText('Vierzehn Tage')
  expect(bold.tagName).toBe('STRONG')
  expect(screen.getByText('erstens').tagName).toBe('LI')
  expect(screen.getByText(/zweitens <i>kursiv<\/i>/)).toBeInTheDocument()
  expect(document.querySelector('i')).toBeNull()
})
