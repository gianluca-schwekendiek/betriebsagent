import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { BookInvoiceArgs, DraftQueryArgs, Invoice } from '../api/client'
import { caseDetail, changeApproval, renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

const BOOKING: BookInvoiceArgs = {
  invoice_id: 'c1',
  supplier_id: 'L-2003',
  supplier_name: 'Verpackung Testsee KG',
  invoice_number: 'RE-2003-1120',
  invoice_date: '2026-11-20',
  due_date: '2026-12-20',
  order_reference: 'PO-4007',
  currency: 'EUR',
  net_total: '740.00',
  tax_total: '140.60',
  gross_total: '880.60',
  account: '6800',
  account_name: 'Porto und Versand',
  lines: [{ description: 'Versandkarton L', quantity: '400', unit_price: '1.05', tax_rate: '19.00' }],
  file_name: 'rechnung.xml',
  file_sha256: 'a'.repeat(64),
}

const QUERY: DraftQueryArgs = {
  invoice_id: 'c1',
  recipient: 'l2003@lieferanten.beispiel.test',
  subject: 'Rückfrage zu Ihrer Rechnung RE-2003-1121',
  text: 'Sehr geehrte Damen und Herren,\n\n- Der Rechnungsbetrag weicht von unserer Bestellung ab.',
}

function invoice(changes: Partial<Invoice> = {}): Invoice {
  return {
    case: { ...caseDetail({ id: 'c1', title: 'Eingangsrechnung: rechnung.pdf' }), task: 'invoice' },
    source: 'upload',
    file_name: 'rechnung.pdf',
    media_type: 'application/pdf',
    size: 2048,
    sha256: 'a'.repeat(64),
    mail_sender: null,
    read: 'text',
    read_reason: null,
    fields_source: 'model',
    fields: {
      number: 'RE-2004-1126',
      issue_date: '2026-11-26',
      due_date: '2026-12-26',
      service_date: '2026-11-26',
      currency: 'EUR',
      order_reference: 'PO-4010',
      seller: {
        name: 'Druckhaus <b>Mustertal</b> GmbH',
        vat_id: 'DE000002004',
        tax_number: null,
        street: 'Talstraße 14',
        postal_code: '00007',
        city: 'Testsee',
        email: null,
      },
      net_total: '130.00',
      tax_total: '24.70',
      gross_total: '154.70',
      tax_rates: ['19'],
      lines: [],
    },
    supplier: { id: 'L-2004', name: 'Druckhaus Mustertal GmbH', default_account: '6815' },
    order_total: '130.00',
    issues: [{ code: 'amount_differs', text: 'Der Rechnungsbetrag weicht von unserer Bestellung ab.' }],
    proposal: 'query',
    query_case_id: null,
    ...changes,
  }
}

it('uploads the file as it is, with its name, a request ID and the CSRF token', async () => {
  const sent = renderApp('/rechnungen', {
    'GET /api/invoices': () => ({ body: [] }),
    'POST /api/invoices': () => ({ status: 201, body: invoice() }),
    'GET /api/cases/c1': () => ({ body: caseDetail({ task: 'invoice' }) }),
    'GET /api/invoices/c1': () => ({ body: invoice() }),
  })
  const file = new File(['<Invoice/>'], 'Rechnung März.xml', { type: 'text/xml' })
  const input = await screen.findByLabelText<HTMLInputElement>('Rechnungsdatei')
  await userEvent.upload(input, file)
  expect(input.files?.[0]).toBe(file)
  const submit = screen.getByRole('button', { name: 'Rechnung hochladen' })
  await waitFor(() => expect(submit).toBeEnabled())
  await userEvent.click(submit)
  expect(await screen.findByText('Eingangsrechnung')).toBeInTheDocument()
  expect(sent.map((request) => request.path)).toEqual(['/api/invoices'])
  const calls = vi.mocked(fetch).mock.calls.filter(([, init]) => init?.method === 'POST')
  const init = calls[0]?.[1]
  const headers = new Headers(init?.headers)
  expect(init?.body).toBe(file)
  expect(headers.get('Content-Type')).toBe('application/xml')
  expect(headers.get('X-File-Name')).toBe('Rechnung%20M%C3%A4rz.xml')
  expect(headers.get('X-CSRF-Token')).toBe('csrf')
  expect(headers.get('X-Request-Id')).toMatch(/^[0-9a-f-]{36}$/)
})

it('refuses a file over 5 MB without sending it', async () => {
  const sent = renderApp('/rechnungen', { 'GET /api/invoices': () => ({ body: [] }) })
  const file = new File([new Uint8Array(5_000_001)], 'gross.pdf', { type: 'application/pdf' })
  await userEvent.upload(await screen.findByLabelText('Rechnungsdatei'), file)
  expect(screen.getByText('Die Datei ist größer als 5 MB.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Rechnung hochladen' })).toBeDisabled()
  expect(sent).toEqual([])
})

it('shows what was read as plain text and marks values from the AI as unchecked', async () => {
  renderApp('/vorgaenge/c1', {
    'GET /api/cases/c1': () => ({ body: caseDetail({ task: 'invoice' }) }),
    'GET /api/invoices/c1': () => ({ body: invoice() }),
  })
  expect(await screen.findByText('von der KI gelesen, ungeprüft')).toBeInTheDocument()
  expect(screen.getByText(/Druckhaus <b>Mustertal<\/b> GmbH/)).toBeInTheDocument()
  expect(document.querySelector('dd b')).toBeNull()
  expect(screen.getByText('Der Rechnungsbetrag weicht von unserer Bestellung ab.')).toBeInTheDocument()
})

it('says that the bank details of a proposed booking are not checked', async () => {
  renderApp('/vorgaenge/c1', {
    'GET /api/cases/c1': () => ({ body: caseDetail({ task: 'invoice' }) }),
    'GET /api/invoices/c1': () => ({ body: invoice({ issues: [], proposal: 'book' }) }),
  })
  expect(await screen.findByText(/^Buchung vorgeschlagen\./)).toHaveTextContent('Die Bankverbindung ist nicht geprüft.')
})

it('does not ask for invoice data on other cases', async () => {
  renderApp('/vorgaenge/c1', { 'GET /api/cases/c1': () => ({ body: caseDetail() }) })
  expect(await screen.findByText('Verlauf')).toBeInTheDocument()
  expect(screen.queryByText('Eingangsrechnung')).toBeNull()
  const paths = vi.mocked(fetch).mock.calls.map(([input]) => (input instanceof Request ? input.url : input.toString()))
  expect(paths).not.toContain('/api/invoices/c1')
})

it('changes only the account of a booking, to one of the list', async () => {
  const booking = changeApproval(
    { action: 'book_invoice', proposed_args: BOOKING, approved_args: null },
    { system: 'mock-accounting' },
  )
  const sent = renderApp('/freigaben/a1', {
    'GET /api/approvals/a1': () => ({ body: booking }),
    'GET /api/invoice-options': () => ({
      body: { accounts: [{ number: '6815', name: 'Bürobedarf' }, { number: '6800', name: 'Porto und Versand' }] },
    }),
    'POST /api/approvals/a1/decision': () => ({ body: booking }),
  })
  expect(await screen.findByText('Rechnung buchen')).toBeInTheDocument()
  expect(screen.getByText('Versandkarton L: 400 × 1.05 (USt 19.00 %)')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Ändern' }))
  await waitFor(() => expect(screen.getAllByRole('option')).toHaveLength(2))
  await userEvent.selectOptions(screen.getByLabelText('Sachkonto'), '6815')
  await userEvent.click(screen.getByRole('button', { name: 'Geänderte Werte freigeben' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0]?.body).toEqual({
    kind: 'change',
    fingerprint: 'f'.repeat(64),
    args: { ...BOOKING, account: '6815', account_name: 'Bürobedarf' },
  })
})

it('lets a query be edited before it becomes a draft', async () => {
  const query = changeApproval(
    { action: 'draft_query', proposed_args: QUERY, approved_args: null },
    { system: 'mock-mail' },
  )
  const sent = renderApp('/freigaben/a1', {
    'GET /api/approvals/a1': () => ({ body: query }),
    'POST /api/approvals/a1/decision': () => ({ body: query }),
  })
  expect(await screen.findByText('Rückfrage als Entwurf anlegen')).toBeInTheDocument()
  expect(screen.getByText(QUERY.recipient)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Ändern' }))
  const text = screen.getByLabelText('Text')
  await userEvent.clear(text)
  await userEvent.type(text, 'Bitte senden Sie eine korrigierte Rechnung.')
  await userEvent.click(screen.getByRole('button', { name: 'Geänderte Werte freigeben' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0]?.body).toEqual({
    kind: 'change',
    fingerprint: 'f'.repeat(64),
    args: { ...QUERY, text: 'Bitte senden Sie eine korrigierte Rechnung.' },
  })
})
