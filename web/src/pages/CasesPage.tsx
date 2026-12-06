import { useMutation } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/client'
import { Alert, Button } from '../components/ui'
import { InfoTip, ListCard, Panel, PlainText, StatusIcon } from '../work/components'
import { CASE_ICON, CASE_STATUS, CASE_TONE, formatTime } from '../work/labels'
import { useCases, useReloadWork } from '../work/queries'
import { LIST_TITLE } from '../work/styles'

/** Starts a test run (task support). Ticket triage runs in the chat on /chat and in Slack. */
function RequestForm() {
  const [text, setText] = useState('')
  // The same ID for every attempt: sending twice never creates a second case.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID())
  const navigate = useNavigate()
  const reload = useReloadWork()
  const create = useMutation({
    mutationFn: () => api.createCase(requestId, text),
    onSuccess: (created) => navigate(`/vorgaenge/${created.id}`),
    onSettled: reload,
  })

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        create.mutate()
      }}
    >
      <p className="text-sm text-ink">
        Ein KI-Assistent bearbeitet die Anfrage. Bitte nur Testdaten eingeben.{' '}
        <InfoTip>
          Er kann Testsysteme lesen und ein Ticket vorschlagen. Angelegt wird es erst nach einer Freigabe.
        </InfoTip>
      </p>
      <label className="block text-sm text-ink">
        Anfrage
        <textarea
          className="mt-1 block w-full rounded-md border border-field bg-raised px-3 py-2 text-ink"
          rows={4}
          value={text}
          maxLength={10000}
          required
          onChange={(event) => {
            setText(event.target.value)
            // A changed text is a new request.
            setRequestId(crypto.randomUUID())
          }}
        />
      </label>
      {create.isError && <Alert>{create.error.message}</Alert>}
      {/* Icon, size and shape as "Senden" in the chat (decision 0051). */}
      <Button small type="submit" disabled={create.isPending || create.isSuccess}>
        <Send size={16} />
        Anfrage senden
      </Button>
    </form>
  )
}

export function CasesPage() {
  const cases = useCases()
  return (
    <>
      <Panel title="Testanfrage an die KI">
        <RequestForm />
      </Panel>
      <Panel title="Vorgänge">
        {cases.error !== null && <Alert>{cases.error.message}</Alert>}
        {cases.isPending && <p className="text-sm text-muted">Lade …</p>}
        {cases.data?.length === 0 && <p className="text-sm text-muted">Noch keine Vorgänge.</p>}
        <ul className="space-y-1">
          {cases.data?.map((item) => (
            <ListCard key={item.id}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <StatusIcon tone={CASE_TONE[item.status]} icon={CASE_ICON[item.status]} label={CASE_STATUS[item.status]} />
                <Link className={LIST_TITLE} to={`/vorgaenge/${item.id}`}>
                  <PlainText text={item.title} />
                </Link>
                <span className="text-xs text-muted">{formatTime(item.created_at)}</span>
              </div>
              <p className="mt-1 text-sm text-muted">{item.requested_by}</p>
            </ListCard>
          ))}
        </ul>
      </Panel>
    </>
  )
}
