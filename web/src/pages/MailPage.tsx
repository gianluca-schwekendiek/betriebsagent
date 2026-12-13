import { useMutation, useQuery } from '@tanstack/react-query'
import { Inbox, PenLine, Send, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api, type Approval, type MailEntry, type SendMailArgs } from '../api/client'
import { useSession } from '../auth/session'
import { Alert, Button } from '../components/ui'
import { ActionValues, ButtonGroup, GroupButton, ListCard, Panel, PlainText } from '../work/components'
import { DecisionControls } from '../work/decision'
import { formatTime } from '../work/labels'
import { useApprovals, useReloadWork } from '../work/queries'
import { ContactsView } from './ContactsView'
import { INPUT, LABEL, LIST_TITLE } from '../work/styles'

type Tab = 'inbox' | 'drafts' | 'sent' | 'new' | 'contacts'

const TABS: [Tab, string][] = [
  ['inbox', 'Posteingang'],
  ['drafts', 'Entwürfe'],
  ['sent', 'Gesendet'],
  ['new', 'Neue Mail'],
]

/** Contacts with levels (decision 0063) are kept by management in support. */
const CONTACTS_TAB: [Tab, string] = ['contacts', 'Kontakte']

/** Addresses typed with commas, semicolons or spaces between them. */
function addresses(text: string): string[] {
  return text.split(/[\s,;]+/).filter((item) => item !== '')
}

function mailArgs(approval: Approval): SendMailArgs | null {
  if (approval.action !== 'send_mail') return null
  return approval.approved_args ?? approval.proposed_args
}

/** Mails of the mailbox from the index; the conversation of the chosen one below it. */
function InboxView() {
  const mails = useQuery({ queryKey: ['mail', 'messages'], queryFn: api.mails })
  const [chosen, setChosen] = useState<MailEntry | null>(null)
  if (mails.isError) return <Alert>{mails.error.message}</Alert>
  if (mails.data === undefined) return <p className="text-sm text-muted">Wird geladen …</p>
  if (mails.data.length === 0) {
    return <p className="text-sm text-muted">Noch keine Mails im Wissen. Neue Mails kommen alle paar Minuten dazu.</p>
  }
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <ul className="space-y-1" aria-label="Posteingang">
        {mails.data.map((mail) => (
          <ListCard key={`${mail.source}/${mail.external_id}`}>
            <button type="button" className="w-full text-left" onClick={() => setChosen(mail)}>
              <span className={LIST_TITLE}>
                <PlainText text={mail.subject} />
              </span>
              <span className="block text-xs text-muted">
                {mail.sender} · {mail.received} · {mail.external_id}
                {mail.sender_limit_reached === true && ' · Tagesgrenze des Absenders erreicht'}
              </span>
            </button>
          </ListCard>
        ))}
      </ul>
      {chosen !== null && <MailView mail={chosen} all={mails.data} />}
    </div>
  )
}

function MailView({ mail, all }: { mail: MailEntry; all: MailEntry[] }) {
  const navigate = useNavigate()
  const reload = useReloadWork()
  // One ID per mail shown: a double click never creates a second case.
  const [requestId] = useState(() => crypto.randomUUID())
  const reply = useMutation({
    mutationFn: () => api.replyMail(mail.source, mail.external_id, requestId),
    onSuccess: (created) => navigate(`/vorgaenge/${created.id}`),
    onSettled: reload,
  })
  const thread = all.filter((other) => other.thread === mail.thread && other.external_id !== mail.external_id)
  return (
    <section className="rounded-lg border border-line bg-card p-4" aria-label="Mail">
      <h2 className="text-lg font-semibold text-ink">
        <PlainText text={mail.subject} />
      </h2>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 text-sm">
        <dt className="text-muted">Von</dt>
        <dd>{mail.sender}</dd>
        <dt className="text-muted">An</dt>
        <dd>{mail.recipients.join(', ')}</dd>
        <dt className="text-muted">CC</dt>
        <dd>{mail.cc.length > 0 ? mail.cc.join(', ') : '(keine)'}</dd>
        <dt className="text-muted">Empfangen</dt>
        <dd>{mail.received}</dd>
      </dl>
      <p className="mt-3 text-sm">
        <PlainText text={mail.text} />
      </p>
      {reply.isError && <Alert>{reply.error.message}</Alert>}
      <div className="mt-3">
        <Button onClick={() => reply.mutate()} disabled={reply.isPending || reply.isSuccess}>
          <Sparkles size={16} />
          Antwort entwerfen
        </Button>
      </div>
      {thread.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-semibold">Weitere Mails im Verlauf</h3>
          <ul className="mt-1 space-y-1 text-sm">
            {thread.map((other) => (
              <li key={other.external_id}>
                {other.received} · {other.sender}: <PlainText text={other.subject} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

/**
 * Mails of the agent that wait for a decision; deciding works as on the approval page. Every value
 * is on screen, with the copy recipients and the whole text: whoever approves sends exactly that.
 */
function DraftsView() {
  const approvals = useApprovals('open')
  if (approvals.error !== null) return <Alert>{approvals.error.message}</Alert>
  const drafts = (approvals.data ?? []).filter((a) => a.action === 'send_mail' && a.status === 'pending')
  if (drafts.length === 0) return <p className="text-sm text-muted">Keine Mail wartet auf eine Freigabe.</p>
  return (
    <ul className="space-y-2" aria-label="Entwürfe">
      {drafts.map((approval) => {
        const args = mailArgs(approval)
        return (
          <ListCard key={approval.id}>
            <p className={LIST_TITLE}>
              <PlainText text={args?.subject ?? ''} />
            </p>
            <p className="text-xs text-muted">{formatTime(approval.created_at)}</p>
            <div className="mt-2">
              <ActionValues args={approval.proposed_args} />
            </div>
            <p className="mt-2 text-sm text-muted">
              Begründung der KI (ungeprüft): <PlainText text={approval.reason} />
            </p>
            {approval.can_decide ? (
              <DecisionControls approval={approval} small editHref={`/freigaben/${approval.id}`} />
            ) : (
              <p className="mt-1 text-xs text-muted">Freigeben darf die Leitung.</p>
            )}
          </ListCard>
        )
      })}
    </ul>
  )
}

function SentView() {
  const approvals = useApprovals('all')
  if (approvals.error !== null) return <Alert>{approvals.error.message}</Alert>
  const sent = (approvals.data ?? []).filter(
    (a) => a.action === 'send_mail' && a.execution?.outcome === 'executed',
  )
  if (sent.length === 0) return <p className="text-sm text-muted">Noch keine Mail gesendet.</p>
  return (
    <ul className="space-y-1" aria-label="Gesendet">
      {sent.map((approval) => {
        const args = mailArgs(approval)
        return (
          <ListCard key={approval.id}>
            <p className={LIST_TITLE}>
              <PlainText text={args?.subject ?? ''} />
            </p>
            <p className="text-xs text-muted">
              An {args?.recipients.join(', ')} · gesendet {formatTime(approval.execution?.finished_at ?? approval.created_at)}
              {approval.execution?.external_id ? ` · ${approval.execution.external_id}` : ''}
            </p>
          </ListCard>
        )
      })}
    </ul>
  )
}

/** A new mail: written here (optionally from a template) or by the agent from a short description. */
function NewMailView() {
  const navigate = useNavigate()
  const reload = useReloadWork()
  const templates = useQuery({ queryKey: ['mail', 'templates'], queryFn: api.mailTemplates })
  const [mode, setMode] = useState<'form' | 'agent'>('form')
  const [recipients, setRecipients] = useState('')
  const [cc, setCc] = useState('')
  const [subject, setSubject] = useState('')
  const [text, setText] = useState('')
  const [wish, setWish] = useState('')
  const [requestId, setRequestId] = useState(() => crypto.randomUUID())
  const done = (created: { id: string }) => navigate(`/vorgaenge/${created.id}`)
  const write = useMutation({
    mutationFn: () => api.writeMail(requestId, { recipients: addresses(recipients), cc: addresses(cc), subject, text }),
    onSuccess: done,
    onSettled: reload,
  })
  const draft = useMutation({
    mutationFn: () => api.draftMail(requestId, { recipients: addresses(recipients), wish }),
    onSuccess: done,
    onSettled: reload,
  })
  const failed = write.error ?? draft.error
  const busy = write.isPending || draft.isPending
  return (
    <div className="space-y-3">
      <ButtonGroup label="Wer schreibt">
        <GroupButton type="button" onClick={() => setMode('form')} pressed={mode === 'form'} className="px-3 py-1.5 text-sm">
          <PenLine size={16} />
          Selbst schreiben
        </GroupButton>
        <GroupButton type="button" onClick={() => setMode('agent')} pressed={mode === 'agent'} className="px-3 py-1.5 text-sm">
          <Sparkles size={16} />
          Von der KI schreiben lassen
        </GroupButton>
      </ButtonGroup>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          if (mode === 'form') write.mutate()
          else draft.mutate()
        }}
      >
        <label className={LABEL}>
          An (mehrere durch Komma getrennt)
          <input
            className={INPUT}
            value={recipients}
            required={mode === 'form'}
            onChange={(event) => {
              setRecipients(event.target.value)
              setRequestId(crypto.randomUUID())
            }}
          />
        </label>
        {mode === 'form' ? (
          <>
            <label className={LABEL}>
              CC
              <input className={INPUT} value={cc} onChange={(event) => setCc(event.target.value)} />
            </label>
            <label className={LABEL}>
              Vorlage
              <select
                className={INPUT}
                defaultValue=""
                onChange={(event) => {
                  const template = templates.data?.find((t) => t.id === event.target.value)
                  if (template !== undefined) {
                    setSubject(template.title)
                    setText(template.text)
                  }
                }}
              >
                <option value="">(ohne Vorlage)</option>
                {(templates.data ?? []).map((template) => (
                  <option key={template.id} value={template.id}>
                    {template.title}
                  </option>
                ))}
              </select>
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
            <p className="text-xs text-muted">Platzhalter in geschweiften Klammern, etwa {'{Name}'}, bitte vor dem Senden ersetzen.</p>
          </>
        ) : (
          <label className={LABEL}>
            Worum geht es?
            <textarea
              className={INPUT}
              rows={4}
              value={wish}
              maxLength={2000}
              required
              onChange={(event) => setWish(event.target.value)}
            />
          </label>
        )}
        {failed !== null && <Alert>{failed.message}</Alert>}
        <Button type="submit" disabled={busy}>
          <Send size={16} />
          {mode === 'form' ? 'Zur Freigabe vorlegen' : 'Entwurf anfordern'}
        </Button>
        <p className="text-xs text-muted">Gesendet wird erst, wenn die Leitung die Mail freigibt.</p>
      </form>
    </div>
  )
}

/** The page Mail (decision 0060): the agent's mailbox, its drafts and sent mails, and new mails. */
export function MailPage() {
  const [tab, setTab] = useState<Tab>('inbox')
  const user = useSession().data?.user
  const tabs = user?.roles.includes('management') && user.areas.includes('support') ? [...TABS, CONTACTS_TAB] : TABS
  return (
    <Panel title="Mail">
      <p className="mb-3 text-sm text-ink">
        <Inbox size={16} className="mr-1 inline" />
        Das Postfach des Agenten. Eine Mail geht erst nach der Freigabe durch die Leitung hinaus.
      </p>
      <div className="mb-4">
        <ButtonGroup label="Ansicht">
          {tabs.map(([key, label]) => (
            <GroupButton
              key={key}
              type="button"
              onClick={() => setTab(key)}
              pressed={tab === key}
              className="px-3 py-1.5 text-sm"
            >
              {label}
            </GroupButton>
          ))}
        </ButtonGroup>
      </div>
      {tab === 'inbox' && <InboxView />}
      {tab === 'drafts' && <DraftsView />}
      {tab === 'sent' && <SentView />}
      {tab === 'new' && <NewMailView />}
      {tab === 'contacts' && <ContactsView />}
    </Panel>
  )
}
