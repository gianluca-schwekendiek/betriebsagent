import type { Invoice } from '../api/client'
import { Alert } from '../components/ui'
import { Field, Panel, PlainText } from './components'
import { FIELDS_SOURCE } from './labels'
import { useInvoice } from './queries'

const PROPOSAL: Record<string, string> = {
  book: 'Buchung vorgeschlagen. Die Bankverbindung ist nicht geprüft.',
  query: 'Rückfrage an den Lieferanten vorgeschlagen',
}

function text(value: string | null | undefined): string {
  return value === null || value === undefined || value === '' ? '(fehlt)' : value
}

/** What was read from an incoming invoice and what the checks found. Everything shown here comes
 * from a file of unknown origin and is plain text. */
export function InvoiceValues({ invoice }: { invoice: Invoice }) {
  const fields = invoice.fields
  const seller = fields?.seller
  return (
    <dl>
      <Field label="Datei">
        <PlainText text={invoice.file_name} /> ({Math.ceil(invoice.size / 1024)} KB,{' '}
        {invoice.source === 'mail' ? `aus dem Postfach von ${invoice.mail_sender ?? 'unbekannt'}` : 'hochgeladen'})
      </Field>
      {invoice.read === 'rejected' && (
        <Field label="Nicht lesbar">
          <PlainText text={invoice.read_reason ?? ''} />
        </Field>
      )}
      {invoice.fields_source !== null && (
        <Field label="Herkunft der Werte">
          {invoice.fields_source === 'model' ? (
            <span className="rounded bg-warn/15 px-1 text-warn">{FIELDS_SOURCE.model}</span>
          ) : (
            FIELDS_SOURCE[invoice.fields_source]
          )}
        </Field>
      )}
      {fields !== null && seller !== undefined && (
        <>
          <Field label="Rechnungsnummer">
            <PlainText text={text(fields.number)} />
          </Field>
          <Field label="Rechnungsdatum, Leistungsdatum, fällig am">
            <PlainText
              text={`${text(fields.issue_date)}, ${text(fields.service_date)}, ${text(fields.due_date)}`}
            />
          </Field>
          <Field label="Lieferant laut Rechnung">
            <PlainText
              text={`${text(seller.name)}, ${text(seller.street)}, ${text(seller.postal_code)} ${text(seller.city)}`}
            />
          </Field>
          <Field label="USt-IdNr. oder Steuernummer">
            <PlainText text={text(seller.vat_id ?? seller.tax_number)} />
          </Field>
          <Field label="Netto, Umsatzsteuer, Brutto">
            <PlainText
              text={`${text(fields.net_total)} / ${text(fields.tax_total)} / ${text(fields.gross_total)} ${text(fields.currency)}`}
            />
          </Field>
          <Field label="Bestellung">
            <PlainText text={text(fields.order_reference)} />
            {invoice.order_total !== null && ` (bestellt: ${invoice.order_total} netto)`}
          </Field>
        </>
      )}
      {invoice.supplier !== null && (
        <Field label="Lieferant im CRM">
          <PlainText text={`${invoice.supplier.name} (${invoice.supplier.id})`} />
        </Field>
      )}
      {invoice.issues.length > 0 && (
        <Field label="Ergebnis der Prüfung">
          <ul className="list-disc pl-5">
            {invoice.issues.map((issue) => (
              <li key={issue.code}>{issue.text}</li>
            ))}
          </ul>
        </Field>
      )}
      {invoice.proposal !== null && <Field label="Vorschlag">{PROPOSAL[invoice.proposal]}</Field>}
    </dl>
  )
}

/** On the case page: shown only for invoice cases. */
export function InvoicePanel({ caseId, enabled }: { caseId: string; enabled: boolean }) {
  const query = useInvoice(caseId, enabled)
  if (!enabled) return null
  return (
    <Panel title="Eingangsrechnung">
      {query.error !== null && <Alert>{query.error.message}</Alert>}
      {query.data !== undefined && query.data !== null && <InvoiceValues invoice={query.data} />}
    </Panel>
  )
}
