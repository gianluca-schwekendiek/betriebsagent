import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import {
  api,
  type Approval,
  type AssignArgs,
  type CommentArgs,
  type Decision,
  type Execution,
  type StatusArgs,
  type TicketArgs,
  type TicketStatus,
} from '../api/client'
import { Alert, Button } from '../components/ui'
import { ActionValues, Field, Panel, PlainText, TicketValues } from '../work/components'
import {
  ACTION_DONE,
  ACTION_TITLE,
  APPROVAL_STATUS,
  FIELD,
  formatTime,
  OUTCOME,
  TICKET_STATUS,
  URGENCY,
} from '../work/labels'
import { useApproval, useReloadWork, useTicketOptions } from '../work/queries'

const INPUT = 'mt-1 block w-full rounded-md border border-slate-300 px-3 py-2'
const LABEL = 'block text-sm text-slate-700'

function EditForm(props: {
  initial: TicketArgs
  disabled: boolean
  onSubmit: (args: TicketArgs) => void
  onCancel: () => void
}) {
  const [args, setArgs] = useState(props.initial)
  const set = (change: Partial<TicketArgs>) => setArgs((current) => ({ ...current, ...change }))

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        props.onSubmit(args)
      }}
    >
      <label className={LABEL}>
        {FIELD.subject}
        <input
          className={INPUT}
          value={args.subject}
          maxLength={200}
          required
          onChange={(event) => set({ subject: event.target.value })}
        />
      </label>
      <label className={LABEL}>
        {FIELD.description}
        <textarea
          className={INPUT}
          rows={6}
          value={args.description}
          maxLength={20000}
          onChange={(event) => set({ description: event.target.value })}
        />
      </label>
      <label className={LABEL}>
        {FIELD.category}
        <input
          className={INPUT}
          value={args.category}
          maxLength={30}
          required
          onChange={(event) => set({ category: event.target.value })}
        />
      </label>
      <label className={LABEL}>
        {FIELD.urgency}
        <select
          className={INPUT}
          value={args.urgency}
          onChange={(event) => set({ urgency: event.target.value as TicketArgs['urgency'] })}
        >
          {Object.entries(URGENCY).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label className={LABEL}>
        {FIELD.contact_id} (leer = kein Kontakt)
        <input
          className={INPUT}
          value={args.contact_id ?? ''}
          maxLength={64}
          onChange={(event) => set({ contact_id: event.target.value === '' ? null : event.target.value })}
        />
      </label>
      <div className="rounded-md border border-slate-300 p-3">
        <h3 className="text-sm font-semibold">Genau diese Werte werden freigegeben</h3>
        <TicketValues args={args} before={props.initial} />
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <Button type="submit" disabled={props.disabled}>
          Geänderte Werte freigeben
        </Button>
        <Button type="button" disabled={props.disabled} onClick={props.onCancel}>
          Abbrechen
        </Button>
      </div>
    </form>
  )
}

type ChangeArgs = CommentArgs | StatusArgs | AssignArgs

/** Change form for comments, status changes and assignments. */
function ChangeForm(props: {
  initial: ChangeArgs
  disabled: boolean
  onSubmit: (args: ChangeArgs) => void
  onCancel: () => void
}) {
  const [args, setArgs] = useState<ChangeArgs>(props.initial)
  const options = useTicketOptions()
  const assignees = options.data?.assignees ?? []

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        props.onSubmit(args)
      }}
    >
      <label className={LABEL}>
        Ticket
        <input
          className={INPUT}
          value={args.ticket_id}
          maxLength={64}
          required
          onChange={(event) => setArgs({ ...args, ticket_id: event.target.value })}
        />
      </label>
      {'text' in args && (
        <label className={LABEL}>
          Kommentar
          <textarea
            className={INPUT}
            rows={6}
            value={args.text}
            maxLength={20000}
            required
            onChange={(event) => setArgs({ ...args, text: event.target.value })}
          />
        </label>
      )}
      {'status' in args && (
        <label className={LABEL}>
          Neuer Status
          <select
            className={INPUT}
            value={args.status}
            onChange={(event) => setArgs({ ...args, status: event.target.value as TicketStatus })}
          >
            {Object.entries(TICKET_STATUS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
      {'assignee_id' in args && (
        <label className={LABEL}>
          Zuständig
          <select
            className={INPUT}
            value={args.assignee_name}
            onChange={(event) => {
              const found = assignees.find((person) => person.name === event.target.value)
              if (found !== undefined) setArgs({ ...args, assignee_name: found.name, assignee_id: found.id })
            }}
          >
            {!assignees.some((person) => person.name === args.assignee_name) && (
              <option value={args.assignee_name}>{args.assignee_name}</option>
            )}
            {assignees.map((person) => (
              <option key={person.name} value={person.name}>
                {person.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {options.error !== null && <Alert>{options.error.message}</Alert>}
      <div className="rounded-md border border-slate-300 p-3">
        <h3 className="text-sm font-semibold">Genau diese Werte werden freigegeben</h3>
        <ActionValues args={args} before={props.initial} />
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <Button type="submit" disabled={props.disabled}>
          Geänderte Werte freigeben
        </Button>
        <Button type="button" disabled={props.disabled} onClick={props.onCancel}>
          Abbrechen
        </Button>
      </div>
    </form>
  )
}

function DecisionPanel({ approval }: { approval: Approval }) {
  // The version on screen when editing started: a newer proposal is refused by the server.
  const [editing, setEditing] = useState<Approval | null>(null)
  const reload = useReloadWork()
  const decide = useMutation({
    mutationFn: (decision: Decision) => api.decide(approval.id, decision),
    onSuccess: () => setEditing(null),
    onSettled: reload,
  })
  // Also blocks a second click until the page shows the new state.
  const disabled = decide.isPending || decide.isSuccess

  return (
    <Panel title="Entscheidung">
      {decide.isError && <Alert>{decide.error.message}</Alert>}
      {editing === null ? (
        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          <Button
            disabled={disabled}
            onClick={() => decide.mutate({ kind: 'approve', fingerprint: approval.fingerprint })}
          >
            Freigeben
          </Button>
          <Button disabled={disabled} onClick={() => setEditing(approval)}>
            Ändern
          </Button>
          <Button
            disabled={disabled}
            onClick={() => decide.mutate({ kind: 'reject', fingerprint: approval.fingerprint })}
          >
            Ablehnen
          </Button>
        </div>
      ) : editing.action === 'create_ticket' ? (
        <EditForm
          initial={editing.proposed_args}
          disabled={disabled}
          onSubmit={(args) => decide.mutate({ kind: 'change', fingerprint: editing.fingerprint, args })}
          onCancel={() => setEditing(null)}
        />
      ) : (
        <ChangeForm
          initial={editing.proposed_args}
          disabled={disabled}
          onSubmit={(args) => decide.mutate({ kind: 'change', fingerprint: editing.fingerprint, args })}
          onCancel={() => setEditing(null)}
        />
      )}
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
            Ticketnummer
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

function ExecutionPanel({ execution }: { execution: Execution }) {
  return (
    <Panel title="Ausführung">
      <dl>
        <Field label="Ergebnis">
          {execution.outcome === null ? 'Wird ausgeführt' : OUTCOME[execution.outcome]}
          {execution.outcome_code !== null && ` (${execution.outcome_code})`}
        </Field>
        {execution.external_id !== null && (
          <Field label="Ticketnummer">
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
                , Ticketnummer <PlainText text={execution.late_external_id} />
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
      {execution !== null && <ExecutionPanel execution={execution} />}
      {execution !== null && needsResolution && approval.can_decide && (
        <ResolutionPanel key={approval.id} approval={approval} execution={execution} />
      )}
    </>
  )
}
