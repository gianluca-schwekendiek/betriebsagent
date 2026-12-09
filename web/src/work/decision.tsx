import { ArrowRight, Check, PenLine, X } from 'lucide-react'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import {
  api,
  type Approval,
  type AssignArgs,
  type BookInvoiceArgs,
  type CommentArgs,
  type Decision,
  type DraftQueryArgs,
  type SendMailArgs,
  type StatusArgs,
  type TicketArgs,
  type TicketStatus,
} from '../api/client'
import { Alert, Button } from '../components/ui'
import { ActionValues, ButtonGroup, GroupButton, TicketValues } from './components'
import { FIELD, TICKET_STATUS, URGENCY } from './labels'
import { useInvoiceOptions, useReloadWork, useTicketOptions } from './queries'
import { GROUP_ACTION, INPUT, LABEL } from './styles'

/** Large buttons side by side on the approval page; small ones in a row in the chat. */
function buttonRow(small: boolean, columns: string): string {
  return small ? 'flex flex-wrap gap-2' : `grid gap-2 ${columns}`
}

function FormButtons(props: { small: boolean; disabled: boolean; onCancel: () => void }) {
  return (
    <div className={buttonRow(props.small, 'sm:grid-cols-2')}>
      <Button type="submit" small={props.small} disabled={props.disabled}>
        Geänderte Werte freigeben
      </Button>
      <Button type="button" small={props.small} disabled={props.disabled} onClick={props.onCancel}>
        Abbrechen
      </Button>
    </div>
  )
}

function EditForm(props: {
  initial: TicketArgs
  disabled: boolean
  onSubmit: (args: TicketArgs) => void
  onCancel: () => void
  small: boolean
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
      <div className="rounded-md border border-line p-3">
        <h3 className="text-sm font-semibold">Genau diese Werte werden freigegeben</h3>
        <TicketValues args={args} before={props.initial} />
      </div>
      <FormButtons small={props.small} disabled={props.disabled} onCancel={props.onCancel} />
    </form>
  )
}

/** A booking: only the expense account may change, and only to one of the configured list. */
function BookingForm(props: {
  initial: BookInvoiceArgs
  disabled: boolean
  onSubmit: (args: BookInvoiceArgs) => void
  onCancel: () => void
  small: boolean
}) {
  const [args, setArgs] = useState(props.initial)
  const options = useInvoiceOptions()
  const accounts = options.data?.accounts ?? []

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        props.onSubmit(args)
      }}
    >
      <label className={LABEL}>
        Sachkonto
        <select
          className={INPUT}
          value={args.account}
          onChange={(event) => {
            const found = accounts.find((account) => account.number === event.target.value)
            if (found !== undefined) setArgs({ ...args, account: found.number, account_name: found.name })
          }}
        >
          {!accounts.some((account) => account.number === args.account) && (
            <option value={args.account}>
              {args.account} {args.account_name}
            </option>
          )}
          {accounts.map((account) => (
            <option key={account.number} value={account.number}>
              {account.number} {account.name}
            </option>
          ))}
        </select>
      </label>
      {options.error !== null && <Alert>{options.error.message}</Alert>}
      <div className="rounded-md border border-line p-3">
        <h3 className="text-sm font-semibold">Genau diese Werte werden freigegeben</h3>
        <ActionValues args={args} before={props.initial} />
      </div>
      <FormButtons small={props.small} disabled={props.disabled} onCancel={props.onCancel} />
    </form>
  )
}

/** Addresses typed with commas, semicolons or spaces between them. */
function addresses(text: string): string[] {
  return text.split(/[\s,;]+/).filter((item) => item !== '')
}

/** A mail of the agent (decision 0060): recipients, cc, subject and text may change; the
 * conversation it answers stays. It goes out only with this approval. */
function MailForm(props: {
  initial: SendMailArgs
  disabled: boolean
  onSubmit: (args: SendMailArgs) => void
  onCancel: () => void
  small: boolean
}) {
  const [recipients, setRecipients] = useState(props.initial.recipients.join(', '))
  const [cc, setCc] = useState(props.initial.cc.join(', '))
  const [subject, setSubject] = useState(props.initial.subject)
  const [text, setText] = useState(props.initial.text)
  const args: SendMailArgs = {
    ...props.initial,
    recipients: addresses(recipients),
    cc: addresses(cc),
    subject,
    text,
  }
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        props.onSubmit(args)
      }}
    >
      <label className={LABEL}>
        An (mehrere durch Komma getrennt)
        <input
          className={INPUT}
          value={recipients}
          required
          onChange={(event) => setRecipients(event.target.value)}
        />
      </label>
      <label className={LABEL}>
        CC
        <input className={INPUT} value={cc} onChange={(event) => setCc(event.target.value)} />
      </label>
      <label className={LABEL}>
        Betreff
        <input
          className={INPUT}
          value={subject}
          maxLength={300}
          required
          onChange={(event) => setSubject(event.target.value)}
        />
      </label>
      <label className={LABEL}>
        Text
        <textarea
          className={INPUT}
          rows={10}
          value={text}
          maxLength={20000}
          required
          onChange={(event) => setText(event.target.value)}
        />
      </label>
      <div className="rounded-md border border-line p-3">
        <h3 className="text-sm font-semibold">Genau diese Werte werden freigegeben</h3>
        <ActionValues args={args} before={props.initial} />
      </div>
      <FormButtons small={props.small} disabled={props.disabled} onCancel={props.onCancel} />
    </form>
  )
}

/** A query to the supplier: subject and text may change; it is only a draft, nothing is sent. */
function QueryForm(props: {
  initial: DraftQueryArgs
  disabled: boolean
  onSubmit: (args: DraftQueryArgs) => void
  onCancel: () => void
  small: boolean
}) {
  const [args, setArgs] = useState(props.initial)
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        props.onSubmit(args)
      }}
    >
      <label className={LABEL}>
        Betreff
        <input
          className={INPUT}
          value={args.subject}
          maxLength={300}
          required
          onChange={(event) => setArgs({ ...args, subject: event.target.value })}
        />
      </label>
      <label className={LABEL}>
        Text
        <textarea
          className={INPUT}
          rows={10}
          value={args.text}
          maxLength={20000}
          required
          onChange={(event) => setArgs({ ...args, text: event.target.value })}
        />
      </label>
      <div className="rounded-md border border-line p-3">
        <h3 className="text-sm font-semibold">Genau diese Werte werden freigegeben</h3>
        <ActionValues args={args} before={props.initial} />
      </div>
      <FormButtons small={props.small} disabled={props.disabled} onCancel={props.onCancel} />
    </form>
  )
}

type ChangeArgs = CommentArgs | StatusArgs | AssignArgs

/** Change form for comments, status changes and assignments. */
function ChangeForm(props: {
  initial: ChangeArgs
  system: string
  disabled: boolean
  onSubmit: (args: ChangeArgs) => void
  onCancel: () => void
  small: boolean
}) {
  const [args, setArgs] = useState<ChangeArgs>(props.initial)
  const options = useTicketOptions()
  // The people of the approval's own ticket system, which may differ from the configured one.
  const assignees = options.data?.assignees_by_system[props.system] ?? []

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
      <div className="rounded-md border border-line p-3">
        <h3 className="text-sm font-semibold">Genau diese Werte werden freigegeben</h3>
        <ActionValues args={args} before={props.initial} />
      </div>
      <FormButtons small={props.small} disabled={props.disabled} onCancel={props.onCancel} />
    </form>
  )
}

/** Approve, change or reject an open approval: on the approval page, in the chat and in the list, with the
 * same rules. `small` keeps the buttons unobtrusive; with `editHref`, changing happens on that page. `openHref`
 * adds "→ Freigabe" to the group, a link to the approval page (in the chat, 08.12.2026). */
export function DecisionControls({
  approval,
  small = false,
  editHref,
  openHref,
}: {
  approval: Approval
  small?: boolean
  editHref?: string
  openHref?: string
}) {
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

  // One group of three answers (decision 0051): small in the chat and the list, wide on the approval page.
  const size = small ? 'px-3 py-1 text-xs' : 'px-4 py-2 text-sm'
  return (
    <>
      {decide.isError && <Alert>{decide.error.message}</Alert>}
      {editing === null ? (
        <div className="mt-3">
          <ButtonGroup label="Entscheidung" wide={!small}>
            <GroupButton
              className={size}
              disabled={disabled}
              onClick={() => decide.mutate({ kind: 'approve', fingerprint: approval.fingerprint })}
            >
              <Check size={16} />
              Freigeben
            </GroupButton>
            {editHref === undefined ? (
              <GroupButton
                className={size}
                disabled={disabled}
                onClick={() => setEditing(approval)}
                aria-label="Ändern"
                title="Ändern"
              >
                <PenLine size={16} />
              </GroupButton>
            ) : (
              <Link
                to={editHref}
                aria-label="Werte ändern"
                title="Werte ändern"
                className={`inline-flex items-center justify-center ${GROUP_ACTION} ${size}`}
              >
                <PenLine size={16} />
              </Link>
            )}
            <GroupButton
              className={size}
              disabled={disabled}
              onClick={() => decide.mutate({ kind: 'reject', fingerprint: approval.fingerprint })}
            >
              <X size={16} />
              Ablehnen
            </GroupButton>
            {openHref !== undefined && (
              <Link to={openHref} className={`inline-flex items-center justify-center gap-2 ${GROUP_ACTION} ${size}`}>
                <ArrowRight size={16} />
                Freigabe
              </Link>
            )}
          </ButtonGroup>
        </div>
      ) : editing.action === 'create_ticket' ? (
        <EditForm
          initial={editing.proposed_args}
          disabled={disabled}
          small={small}
          onSubmit={(args) => decide.mutate({ kind: 'change', fingerprint: editing.fingerprint, args })}
          onCancel={() => setEditing(null)}
        />
      ) : editing.action === 'book_invoice' ? (
        <BookingForm
          initial={editing.proposed_args}
          disabled={disabled}
          small={small}
          onSubmit={(args) => decide.mutate({ kind: 'change', fingerprint: editing.fingerprint, args })}
          onCancel={() => setEditing(null)}
        />
      ) : editing.action === 'draft_query' ? (
        <QueryForm
          initial={editing.proposed_args}
          disabled={disabled}
          small={small}
          onSubmit={(args) => decide.mutate({ kind: 'change', fingerprint: editing.fingerprint, args })}
          onCancel={() => setEditing(null)}
        />
      ) : editing.action === 'send_mail' ? (
        <MailForm
          initial={editing.proposed_args}
          disabled={disabled}
          small={small}
          onSubmit={(args) => decide.mutate({ kind: 'change', fingerprint: editing.fingerprint, args })}
          onCancel={() => setEditing(null)}
        />
      ) : (
        <ChangeForm
          initial={editing.proposed_args}
          system={editing.system}
          disabled={disabled}
          small={small}
          onSubmit={(args) => decide.mutate({ kind: 'change', fingerprint: editing.fingerprint, args })}
          onCancel={() => setEditing(null)}
        />
      )}
    </>
  )
}
