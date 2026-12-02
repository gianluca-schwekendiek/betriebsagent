import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/client'
import { Alert, Button } from '../components/ui'
import { Panel, PlainText } from '../work/components'
import { CASE_STATUS, formatTime } from '../work/labels'
import { useCases, useReloadWork } from '../work/queries'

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
      <p className="text-sm text-slate-700">
        Ein KI-Assistent bearbeitet die Anfrage. Bitte nur Testdaten eingeben. Er kann Testsysteme lesen und ein Ticket
        vorschlagen. Angelegt wird es erst nach einer Freigabe.
      </p>
      <label className="block text-sm text-slate-700">
        Anfrage
        <textarea
          className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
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
      <Button type="submit" disabled={create.isPending || create.isSuccess}>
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
        {cases.isPending && <p className="text-sm text-slate-600">Lade …</p>}
        {cases.data?.length === 0 && <p className="text-sm text-slate-600">Noch keine Vorgänge.</p>}
        <ul className="divide-y divide-slate-200">
          {cases.data?.map((item) => (
            <li key={item.id} className="py-3">
              <Link className="font-medium text-slate-900 underline" to={`/vorgaenge/${item.id}`}>
                <PlainText text={item.title} />
              </Link>
              <p className="text-sm text-slate-700">{CASE_STATUS[item.status]}</p>
              <p className="text-xs text-slate-500">
                {formatTime(item.created_at)}, {item.requested_by}
              </p>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  )
}
