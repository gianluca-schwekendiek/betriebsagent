import { useMutation } from '@tanstack/react-query'
import { MessageSquarePlus, Send } from 'lucide-react'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, type ChatMessage, type Conversation, type ConversationSummary, type LinkCode } from '../api/client'
import { Alert, Button } from '../components/ui'
import { ActionValues, Panel, PlainText } from '../work/components'
import { DecisionControls } from '../work/decision'
import { documentPath } from '../work/knowledge'
import { APPROVAL_STATUS, formatTime } from '../work/labels'
import { MarkdownText } from '../work/markdown'
import { useApproval, useConversation, useConversations, useReloadWork, useSlackLink } from '../work/queries'

/** Shown before the first message: every channel says that an AI answers. */
const AI_HINT =
  'Hier antwortet eine KI. Sie sucht im Wissen, liest Tickets und Kontakte und schlägt Änderungen nur vor: ' +
  'Jede Änderung prüft und gibt ein Mensch frei. Bitte nur Testdaten eingeben.'

const CHANNEL: Record<ConversationSummary['channel'], string> = {
  web: 'Web',
  slack: 'Slack',
  phone: 'Telefon',
}

const KIND_LABEL: Record<string, string> = {
  notice: 'Hinweis',
  proposal: 'Vorschlag zur Freigabe',
  result: 'Ergebnis',
  handover: 'An einen Menschen übergeben',
  error: 'Hinweis',
}

function MessageForm(props: {
  label: string
  disabled: boolean
  send: (requestId: string, text: string) => Promise<unknown>
}) {
  const [text, setText] = useState('')
  // The same ID for every attempt: sending twice never adds a second message.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID())
  const reload = useReloadWork()
  const send = useMutation({
    mutationFn: () => props.send(requestId, text),
    onSuccess: () => {
      setText('')
      setRequestId(crypto.randomUUID())
    },
    onSettled: reload,
  })

  return (
    <form
      className="space-y-2 border-t border-line p-4"
      onSubmit={(event) => {
        event.preventDefault()
        send.mutate()
      }}
    >
      <div className="flex items-end gap-2">
        <label className="min-w-0 flex-1 text-sm text-ink">
          <span className="sr-only">{props.label}</span>
          <textarea
            className="block w-full resize-y rounded-lg border border-field bg-raised px-3 py-2 text-ink"
            rows={2}
            placeholder={`${props.label} …`}
            value={text}
            maxLength={10000}
            required
            onChange={(event) => {
              setText(event.target.value)
              // A changed text is a new message.
              setRequestId(crypto.randomUUID())
            }}
          />
        </label>
        <Button small type="submit" disabled={props.disabled || send.isPending}>
          <Send size={16} />
          Senden
        </Button>
      </div>
      {send.isError && <Alert>{send.error.message}</Alert>}
    </form>
  )
}

/** Decide on a proposal right in the chat: the values and the reason first, then the same buttons as on the
 * approval page. Without the approval (not loaded, no access), only the link below remains. */
function ProposalDecision({ approvalId }: { approvalId: string }) {
  const { data: approval } = useApproval(approvalId)
  if (approval === undefined) return null

  return (
    <div className="mt-3 border-t border-line pt-3">
      <h3 className="text-sm font-semibold">
        {approval.approved_args === null ? 'Vorgeschlagene Werte' : 'Freigegebene Werte'}
      </h3>
      <ActionValues args={approval.approved_args ?? approval.proposed_args} before={approval.proposed_args} />
      <h3 className="mt-3 text-sm font-semibold">Begründung der KI (ungeprüft)</h3>
      <p className="text-sm">
        <PlainText text={approval.reason} />
      </p>
      {approval.status !== 'pending' ? (
        <p className="mt-3 text-sm font-semibold">
          {APPROVAL_STATUS[approval.status]}
          {approval.decided_by !== null && ` von ${approval.decided_by}`}
          {approval.decided_at !== null && `, ${formatTime(approval.decided_at)}`}
        </p>
      ) : approval.can_decide ? (
        <DecisionControls key={approval.id} approval={approval} small />
      ) : (
        <p className="mt-3 text-sm text-ink">Mit deiner Rolle kannst du hier nicht entscheiden.</p>
      )}
    </div>
  )
}

function Message({ message }: { message: ChatMessage }) {
  const own = message.role === 'user'
  const label = KIND_LABEL[message.kind]
  return (
    <li
      className={
        own
          ? 'ml-auto w-fit max-w-[80%] rounded-2xl bg-raised px-4 py-3'
          : 'mr-auto w-fit max-w-[88%] rounded-2xl border border-line bg-ground px-4 py-3'
      }
    >
      <p className="text-xs text-muted">
        {own ? 'Du' : 'KI-Assistent'}
        {label !== undefined && ` · ${label}`} · {formatTime(message.created_at)}
      </p>
      {/* Only answers of the model are Markdown; own messages and fixed texts are shown as they are. */}
      {message.role === 'agent' && message.kind === 'answer' ? (
        <MarkdownText text={message.text} />
      ) : (
        <p className="mt-1 text-sm">
          <PlainText text={message.text} />
        </p>
      )}
      {message.sources.length > 0 && (
        <ul className="mt-2 text-xs text-muted">
          {message.sources.map((source) => (
            <li key={source.label}>
              [<PlainText text={source.label} />]{' '}
              {/* The knowledge page checks the rights again; older messages have no link. */}
              {source.external_id === null ? (
                <PlainText text={source.title} />
              ) : (
                <Link className="underline" to={documentPath(source.source, source.external_id)}>
                  <PlainText text={source.title} />
                </Link>
              )}
              , <PlainText text={source.heading} />
            </li>
          ))}
        </ul>
      )}
      {message.kind === 'proposal' && message.approval_id !== null && (
        <ProposalDecision approvalId={message.approval_id} />
      )}
      {message.approval_id !== null && (
        <Link className="mt-2 inline-block text-sm underline" to={`/freigaben/${message.approval_id}`}>
          Zur Freigabe
        </Link>
      )}
    </li>
  )
}

/** The frame of the right column: header, a scrolling middle and the input at the bottom. */
function ThreadFrame({ title, children, form }: { title: string; children: ReactNode; form: ReactNode }) {
  return (
    <section className="flex h-[calc(100vh-6rem)] min-h-[28rem] flex-col rounded-xl border border-line bg-card">
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
        <h1 className="min-w-0 flex-1 truncate text-base font-semibold">{title}</h1>
        <span className="text-xs text-muted">Hier antwortet eine KI</span>
      </header>
      {/* Newest at the bottom; older messages scroll up and fade out under the header (decision 0051). */}
      <div className="fade-top flex min-h-0 flex-1 flex-col-reverse overflow-y-auto">
        <div className="px-5 pt-16 pb-4">{children}</div>
      </div>
      {form}
    </section>
  )
}

function Thread({ conversation }: { conversation: Conversation }) {
  return (
    <ThreadFrame
      title={conversation.title}
      form={
        <MessageForm
          label="Nachricht"
          disabled={conversation.busy}
          send={(requestId, text) => api.postMessage(conversation.id, requestId, text)}
        />
      }
    >
      <ol className="flex flex-col gap-3">
        {conversation.messages.map((message) => (
          <Message key={message.id} message={message} />
        ))}
      </ol>
      {conversation.busy && (
        <p role="status" className="mt-3 text-sm text-muted">
          Die KI arbeitet an deiner Nachricht …
        </p>
      )}
    </ThreadFrame>
  )
}

export function ConversationPage() {
  const { id = '' } = useParams()
  const query = useConversation(id)
  let content: ReactNode
  if (query.isPending) content = <p className="p-6 text-muted">Lade …</p>
  else if (query.data === undefined) {
    content = (
      <Panel title="Chat">
        <Alert>{query.error?.message ?? 'Der Chat konnte nicht geladen werden.'}</Alert>
      </Panel>
    )
  } else {
    content = (
      <>
        {query.error !== null && <Alert>Nicht aktuell: {query.error.message}</Alert>}
        <Thread conversation={query.data} />
      </>
    )
  }
  return <ChatLayout current={id}>{content}</ChatLayout>
}

/** Links the Slack account with a one-time code; here the second factor of the web UI applies. */
function SlackPanel() {
  const link = useSlackLink()
  const reload = useReloadWork()
  const [code, setCode] = useState<LinkCode | null>(null)
  const create = useMutation({ mutationFn: api.slackLinkCode, onSuccess: setCode })
  const unlink = useMutation({
    mutationFn: api.slackUnlink,
    onSuccess: () => setCode(null),
    onSettled: reload,
  })
  if (link.data === undefined || !link.data.enabled) return null

  return (
    <section className="mt-4 rounded-lg border border-line bg-raised/60 p-3 text-sm">
      <h2 className="mb-1 font-medium">Slack</h2>
      {link.data.linked ? (
        <p className="text-sm text-ink">
          Dein Slack-Konto ist verknüpft{link.data.linked_at !== null && ` seit ${formatTime(link.data.linked_at)}`}.
          Schreib der App in Slack eine Direktnachricht.
        </p>
      ) : (
        <p className="text-sm text-ink">
          Um in Slack mit der KI zu schreiben und dort freizugeben, verknüpfe dein Slack-Konto einmal mit einem Code.
        </p>
      )}
      {code !== null && (
        <p role="status" className="mt-3 rounded-md bg-raised p-3 text-sm">
          Schreib der App in Slack: <span className="font-mono font-semibold">verbinden {code.code}</span> (gültig bis{' '}
          {formatTime(code.expires_at)}, nur einmal)
        </p>
      )}
      {(create.isError || unlink.isError) && <Alert>{(create.error ?? unlink.error)?.message}</Alert>}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button small onClick={() => create.mutate()} disabled={create.isPending}>
          {link.data.linked ? 'Anderes Slack-Konto verknüpfen' : 'Code erzeugen'}
        </Button>
        {link.data.linked && (
          <Button small onClick={() => unlink.mutate()} disabled={unlink.isPending}>
            Verknüpfung lösen
          </Button>
        )}
      </div>
    </section>
  )
}

/** A calm dot at the right (decision 0051): blue while the AI works, yellow while an approval is open. */
function ChatState({ busy, waiting }: { busy: boolean; waiting: boolean }) {
  if (!busy && !waiting) return null
  const label = busy ? 'Die KI arbeitet noch' : 'Wartet auf eine Freigabe'
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      className={`absolute top-1/2 right-3 size-2 -translate-y-1/2 animate-pulse rounded-full motion-reduce:animate-none ${
        busy ? 'bg-info' : 'bg-warn'
      }`}
    />
  )
}

/** The chats of this person; the current one is marked. Errors stay short: the chat shows its own. */
function ChatList({ current }: { current?: string | undefined }) {
  const conversations = useConversations()
  return (
    <aside className="w-full shrink-0 rounded-xl border border-line bg-card p-3 lg:w-72">
      <Link
        to="/chat"
        aria-label="Neuer Chat"
        // The same size and shape as "Senden" (decision 0051).
        className="inline-flex items-center justify-center gap-2 rounded-md bg-ink px-3 py-1 text-xs text-ground hover:bg-muted"
      >
        <MessageSquarePlus size={16} />
        Chat
      </Link>
      <h2 className="mt-4 mb-1 px-1 text-xs font-medium text-muted">Deine Chats</h2>
      {conversations.error !== null && <p className="px-1 text-xs text-muted">Liste gerade nicht verfügbar.</p>}
      {conversations.isPending && <p className="px-1 text-sm text-muted">Lade …</p>}
      {conversations.data?.length === 0 && <p className="px-1 text-sm text-muted">Noch keine Chats.</p>}
      <ul className="flex flex-col gap-0.5">
        {conversations.data?.map((item) => (
          <li key={item.id}>
            <Link
              to={`/chat/${item.id}`}
              aria-current={item.id === current ? 'page' : undefined}
              className={`relative block rounded-md py-2 pr-7 pl-3 ${item.id === current ? 'bg-raised' : 'hover:bg-raised'}`}
            >
              <span className="block truncate text-sm text-ink">
                <PlainText text={item.title} />
              </span>
              <span className="block text-xs text-muted">
                {CHANNEL[item.channel]}, zuletzt {formatTime(item.updated_at)}
              </span>
              <ChatState busy={item.busy} waiting={item.waiting_approval} />
            </Link>
          </li>
        ))}
      </ul>
      <SlackPanel />
    </aside>
  )
}

/** Two columns (decision 0051): the list on the left, the chat on the right; stacked on small screens. */
function ChatLayout({ current, children }: { current?: string | undefined; children: ReactNode }) {
  return (
    <div className="mx-auto mt-6 flex w-full max-w-6xl flex-col gap-4 lg:flex-row lg:items-start">
      <ChatList current={current} />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

export function ChatPage() {
  const navigate = useNavigate()
  return (
    <ChatLayout>
      <ThreadFrame
        title="Neuer Chat mit der KI"
        form={
          <MessageForm
            label="Dein Anliegen"
            disabled={false}
            send={async (requestId, text) => {
              const started = await api.startConversation(requestId, text)
              await navigate(`/chat/${started.id}`)
            }}
          />
        }
      >
        <p className="mr-auto max-w-[88%] rounded-2xl border border-line bg-ground px-4 py-3 text-sm text-ink">{AI_HINT}</p>
      </ThreadFrame>
    </ChatLayout>
  )
}
