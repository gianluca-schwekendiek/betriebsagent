import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/client'
import { Alert, Button } from '../components/ui'
import { InfoTip, ListCard, Panel, PlainText, StatusIcon } from '../work/components'
import { CASE_ICON, CASE_STATUS, CASE_TONE, formatTime } from '../work/labels'
import { useInvoices, useReloadWork } from '../work/queries'
import { INPUT, LABEL, LIST_TITLE } from '../work/styles'

const MAX_BYTES = 5_000_000

/** Uploads one invoice file. The server reads it only in the sandbox and decides by its content. */
function UploadForm() {
  const [file, setFile] = useState<File | null>(null)
  // The same ID for every attempt with the same file: sending twice never creates a second case.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID())
  const navigate = useNavigate()
  const reload = useReloadWork()
  const upload = useMutation({
    mutationFn: (chosen: File) => api.uploadInvoice(chosen, requestId),
    onSuccess: (created) => navigate(`/vorgaenge/${created.case.id}`),
    onSettled: reload,
  })
  const tooLarge = file !== null && file.size > MAX_BYTES

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        if (file !== null && !tooLarge) upload.mutate(file)
      }}
    >
      <p className="text-sm text-ink">
        Ein KI-Assistent prüft die Rechnung und schlägt eine Buchung oder eine Rückfrage vor. Gebucht wird erst nach
        einer Freigabe. Bitte nur Testdaten hochladen: XRechnung, ZUGFeRD oder PDF, höchstens 5 MB.
      </p>
      <label className={LABEL}>
        Rechnungsdatei
        <input
          className={INPUT}
          type="file"
          accept=".xml,.pdf,application/xml,application/pdf"
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null)
            setRequestId(crypto.randomUUID())
          }}
        />
      </label>
      {tooLarge && <Alert>Die Datei ist größer als 5 MB.</Alert>}
      {upload.isError && <Alert>{upload.error.message}</Alert>}
      {/* Size and shape as "Senden" in the chat (decision 0051). */}
      <Button small type="submit" disabled={file === null || tooLarge || upload.isPending || upload.isSuccess}>
        Rechnung hochladen
      </Button>
    </form>
  )
}

export function InvoicesPage() {
  const invoices = useInvoices()
  return (
    <>
      <Panel title="Eingangsrechnung hochladen">
        <UploadForm />
      </Panel>
      <Panel title="Eingangsrechnungen">
        <p className="mb-3 text-sm text-muted">
          Auch aus dem Postfach des Agenten.{' '}
          <InfoTip>Rechnungen, die an das Postfach des Agenten gehen, erscheinen hier wie hochgeladene.</InfoTip>
        </p>
        {invoices.error !== null && <Alert>{invoices.error.message}</Alert>}
        {invoices.isPending && <p className="text-sm text-muted">Lade …</p>}
        {invoices.data?.length === 0 && <p className="text-sm text-muted">Noch keine Rechnungen.</p>}
        <ul className="space-y-1">
          {invoices.data?.map((invoice) => (
            <ListCard key={invoice.case.id}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <StatusIcon
                  tone={CASE_TONE[invoice.case.status]}
                  icon={CASE_ICON[invoice.case.status]}
                  label={CASE_STATUS[invoice.case.status]}
                />
                <Link className={LIST_TITLE} to={`/vorgaenge/${invoice.case.id}`}>
                  <PlainText text={invoice.file_name} />
                </Link>
                <span className="text-xs text-muted">{formatTime(invoice.case.created_at)}</span>
              </div>
              <p className="mt-1 text-sm text-muted">
                {invoice.case.requested_by}
                {invoice.fields?.number != null && (
                  <>
                    {' '}
                    · Nr. <PlainText text={invoice.fields.number} />
                  </>
                )}
                {invoice.fields?.gross_total != null && ` · ${invoice.fields.gross_total} ${invoice.fields.currency ?? ''}`}
              </p>
            </ListCard>
          ))}
        </ul>
      </Panel>
    </>
  )
}
