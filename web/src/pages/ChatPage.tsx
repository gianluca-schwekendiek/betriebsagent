import { useMutation } from '@tanstack/react-query'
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
      className="mt-4 space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        send.mutate()
      }}
    >
      <label className="block text-sm text-slate-700">
        {props.label}
        <textarea
          className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
          rows={3}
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
      {send.isError && <Alert>{send.error.message}</Alert>}
      <Button type="submit" disabled={props.disabled || send.isPending}>
        Senden
      </Button>
    </form>
  )
}

/** Decide on a proposal right in the chat: the values and the reason first, then the same buttons as on the
 * approval page. Without the approval (not loaded, no access), only the link below remains. */
function ProposalDecision({ approvalId }: { approvalId: string }) {
  const { data: approval } = useApproval(approvalId)
  if (approval === undefined) return null

  return (
    <div className="mt-3 border-t border-slate-200 pt-3">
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
        <p className="mt-3 text-sm text-slate-700">Mit deiner Rolle kannst du hier nicht entscheiden.</p>
      )}
    </div>
  )
}

function Message({ message }: { message: ChatMessage }) {
  const own = message.role === 'user'
  const label = KIND_LABEL[message.kind]
  return (
    <li className={own ? 'ml-8 rounded-lg bg-slate-100 p-3' : 'mr-8 rounded-lg border border-slate-200 bg-white p-3'}>
      <p className="text-xs text-slate-500">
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
        <ul className="mt-2 text-xs text-slate-600">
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

function Thread({ conversation }: { conversation: Conversation }) {
  return (
    <>
      <ol className="space-y-3">
        {conversation.messages.map((message) => (
          <Message key={message.id} message={message} />
        ))}
      </ol>
      {conversation.busy && (
        <p role="status" className="mt-3 text-sm text-slate-600">
          Die KI arbeitet an deiner Nachricht …
        </p>
      )}
      <MessageForm
        label="Nachricht"
        disabled={conversation.busy}
        send={(requestId, text) => api.postMessage(conversation.id, requestId, text)}
      />
    </>
  )
}

export function ConversationPage() {
  const { id = '' } = useParams()
  const query = useConversation(id)
  if (query.isPending) return <p className="p-6 text-slate-600">Lade …</p>
  if (query.data === undefined) {
    return (
      <Panel title="Chat">
        <Alert>{query.error?.message ?? 'Der Chat konnte nicht geladen werden.'}</Alert>
      </Panel>
    )
  }
  return (
    <Panel title="Chat mit der KI">
      {query.error !== null && <Alert>Nicht aktuell: {query.error.message}</Alert>}
      <Thread conversation={query.data} />
      <Link className="mt-4 inline-block text-sm underline" to="/chat">
        Alle Chats
      </Link>
    </Panel>
  )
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
    <Panel title="Slack">
      {link.data.linked ? (
        <p className="text-sm text-slate-700">
          Dein Slack-Konto ist verknüpft{link.data.linked_at !== null && ` seit ${formatTime(link.data.linked_at)}`}.
          Schreib der App in Slack eine Direktnachricht.
        </p>
      ) : (
        <p className="text-sm text-slate-700">
          Um in Slack mit der KI zu schreiben und dort freizugeben, verknüpfe dein Slack-Konto einmal mit einem Code.
        </p>
      )}
      {code !== null && (
        <p role="status" className="mt-3 rounded-md bg-slate-100 p-3 text-sm">
          Schreib der App in Slack: <span className="font-mono font-semibold">verbinden {code.code}</span> (gültig bis{' '}
          {formatTime(code.expires_at)}, nur einmal)
        </p>
      )}
      {(create.isError || unlink.isError) && <Alert>{(create.error ?? unlink.error)?.message}</Alert>}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button onClick={() => create.mutate()} disabled={create.isPending}>
          {link.data.linked ? 'Anderes Slack-Konto verknüpfen' : 'Code erzeugen'}
        </Button>
        {link.data.linked && (
          <Button onClick={() => unlink.mutate()} disabled={unlink.isPending}>
            Verknüpfung lösen
          </Button>
        )}
      </div>
    </Panel>
  )
}

export function ChatPage() {
  const conversations = useConversations()
  const navigate = useNavigate()

  return (
    <>
      <Panel title="Neuer Chat mit der KI">
        <p className="text-sm text-slate-700">{AI_HINT}</p>
        <MessageForm
          label="Dein Anliegen"
          disabled={false}
          send={async (requestId, text) => {
            const started = await api.startConversation(requestId, text)
            await navigate(`/chat/${started.id}`)
          }}
        />
      </Panel>
      <Panel title="Deine Chats">
        {conversations.error !== null && <Alert>{conversations.error.message}</Alert>}
        {conversations.isPending && <p className="text-sm text-slate-600">Lade …</p>}
        {conversations.data?.length === 0 && <p className="text-sm text-slate-600">Noch keine Chats.</p>}
        <ul className="divide-y divide-slate-200">
          {conversations.data?.map((item) => (
            <li key={item.id} className="py-3">
              <Link className="font-medium text-slate-900 underline" to={`/chat/${item.id}`}>
                <PlainText text={item.title} />
              </Link>
              <p className="text-xs text-slate-500">
                {CHANNEL[item.channel]}, zuletzt {formatTime(item.updated_at)}
              </p>
            </li>
          ))}
        </ul>
      </Panel>
      <SlackPanel />
    </>
  )
}
