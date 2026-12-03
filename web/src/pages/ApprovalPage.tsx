import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, type Approval, type Execution } from '../api/client'
import { Alert, Button } from '../components/ui'
import { ActionValues, Field, Panel, PlainText } from '../work/components'
import { DecisionControls } from '../work/decision'
import { ACTION_DONE, ACTION_TITLE, APPROVAL_STATUS, EXTERNAL_ID, formatTime, OUTCOME } from '../work/labels'
import { useApproval, useReloadWork } from '../work/queries'
import { INPUT, LABEL } from '../work/styles'

function DecisionPanel({ approval }: { approval: Approval }) {
  return (
    <Panel title="Entscheidung">
      <DecisionControls approval={approval} />
    </Panel>
  )
}

function ResolutionPanel({ approval, execution }: { approval: Approval; execution: Execution }) {
  const args = approval.approved_args ?? approval.proposed_args
  const done = ACTION_DONE[approval.action]
  const [resolution, setResolution] = useState<'executed' | 'not_executed'>('executed')
  // Changes of an existing ticket: its number is already known.
  const [externalId, setExternalId] = useState('ticket_id' in args ? args.ticket_id : '')
  const [reason, setReason] = useState('')
  const reload = useReloadWork()
  const resolve = useMutation({
    mutationFn: () =>
      api.resolve(approval.id, {
        resolution,
        reason,
        external_id: resolution === 'executed' ? externalId : null,
      }),
    onSettled: reload,
  })

  return (
    <Panel title="Unklares Ergebnis klären">
      <p className="mb-3 text-sm text-slate-700">
        Es ist nicht sicher, {done.check}. Bitte in {approval.system} nachsehen, frühestens ab{' '}
        {formatTime(execution.deadline_at)}. Deine Angabe schreibt nichts in das System. Für einen neuen Versuch ist
        eine neue Anfrage nötig.
      </p>
      {resolve.isError && <Alert>{resolve.error.message}</Alert>}
      <form
        className="mt-3 space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          resolve.mutate()
        }}
      >
        <label className={LABEL}>
          Was hast du gefunden?
          <select
            className={INPUT}
            value={resolution}
            onChange={(event) => setResolution(event.target.value as typeof resolution)}
          >
            <option value="executed">{done.done}</option>
            <option value="not_executed">{done.notDone}</option>
          </select>
        </label>
        {resolution === 'executed' && (
          <label className={LABEL}>
            {EXTERNAL_ID[approval.action]}
            <input
              className={INPUT}
              value={externalId}
              maxLength={64}
              required
              onChange={(event) => setExternalId(event.target.value)}
            />
          </label>
        )}
        <label className={LABEL}>
          Wie hast du das geprüft?
          <textarea
            className={INPUT}
            rows={3}
            value={reason}
            maxLength={2000}
            required
            onChange={(event) => setReason(event.target.value)}
          />
        </label>
        <Button type="submit" disabled={resolve.isPending || resolve.isSuccess}>
          Ergebnis eintragen
        </Button>
      </form>
    </Panel>
  )
}

function ExecutionPanel({ execution, label }: { execution: Execution; label: string }) {
  return (
    <Panel title="Ausführung">
      <dl>
        <Field label="Ergebnis">
          {execution.outcome === null ? 'Wird ausgeführt' : OUTCOME[execution.outcome]}
          {execution.outcome_code !== null && ` (${execution.outcome_code})`}
        </Field>
        {execution.external_id !== null && (
          <Field label={label}>
            <PlainText text={execution.external_id} />
          </Field>
        )}
        {execution.resolution !== null && (
          <Field label={`Geklärt von ${execution.resolved_by ?? 'unbekannt'}`}>
            {OUTCOME[execution.resolution]}: <PlainText text={execution.resolution_reason ?? ''} />
          </Field>
        )}
        {execution.late_outcome !== null && (
          <Field label="Achtung: Nach der Klärung kam noch ein Ergebnis">
            {OUTCOME[execution.late_outcome]}
            {execution.late_external_id !== null && (
              <>
                , {label} <PlainText text={execution.late_external_id} />
              </>
            )}
            . Bitte erneut im Zielsystem prüfen.
          </Field>
        )}
      </dl>
    </Panel>
  )
}

export function ApprovalPage() {
  const { id = '' } = useParams()
  const query = useApproval(id)
  if (query.isPending) return <p className="p-6 text-slate-600">Lade …</p>
  if (query.data === undefined) {
    return (
      <Panel title="Freigabe">
        <Alert>{query.error?.message ?? 'Die Freigabe konnte nicht geladen werden.'}</Alert>
      </Panel>
    )
  }
  const approval = query.data
  const { execution } = approval
  const needsResolution = execution?.outcome === 'unknown' && execution.resolution === null

  return (
    <>
      <Panel title={ACTION_TITLE[approval.action]}>
        {query.error !== null && <Alert>Nicht aktuell: {query.error.message}</Alert>}
        <dl className="grid gap-x-4 sm:grid-cols-2">
          <Field label="Zielsystem">{approval.system}</Field>
          <Field label="Status">{APPROVAL_STATUS[approval.status]}</Field>
          <Field label="Angefragt von">{approval.requested_by}</Field>
          <Field label="Vorgeschlagen am">{formatTime(approval.created_at)}</Field>
          {approval.status === 'pending' ? (
            <Field label="Entscheidung möglich bis">{formatTime(approval.expires_at)}</Field>
          ) : (
            approval.decided_by !== null &&
            approval.decided_at !== null && (
              <Field label="Entschieden von">
                {approval.decided_by}, {formatTime(approval.decided_at)}
              </Field>
            )
          )}
        </dl>
        <h3 className="mt-4 text-sm font-semibold">
          {approval.approved_args === null ? 'Vorgeschlagene Werte' : 'Freigegebene Werte'}
        </h3>
        <ActionValues args={approval.approved_args ?? approval.proposed_args} before={approval.proposed_args} />
        <h3 className="mt-4 text-sm font-semibold">Begründung der KI (ungeprüft)</h3>
        <p className="text-sm">
          <PlainText text={approval.reason} />
        </p>
        <Link className="mt-4 inline-block text-sm underline" to={`/vorgaenge/${approval.case_id}`}>
          Vorgang mit Anfrage und Verlauf
        </Link>
      </Panel>
      {approval.status === 'pending' && approval.can_decide && (
        <DecisionPanel key={approval.id} approval={approval} />
      )}
      {approval.status === 'pending' && !approval.can_decide && (
        <Panel title="Entscheidung">
          <p className="text-sm text-slate-700">Mit deiner Rolle kannst du hier nicht entscheiden.</p>
        </Panel>
      )}
      {execution !== null && <ExecutionPanel execution={execution} label={EXTERNAL_ID[approval.action]} />}
      {execution !== null && needsResolution && approval.can_decide && (
        <ResolutionPanel key={approval.id} approval={approval} execution={execution} />
      )}
    </>
  )
}
