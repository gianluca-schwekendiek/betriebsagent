import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, type ChatMessage, type Conversation } from '../api/client'
import { Alert, Button } from '../components/ui'
import { Panel, PlainText } from '../work/components'
import { formatTime } from '../work/labels'
import { useConversation, useConversations, useReloadWork } from '../work/queries'

/** Shown before the first message: every channel says that an AI answers. */
const AI_HINT =
  'Hier antwortet eine KI. Sie sucht im Wissen, liest Tickets und Kontakte und schlägt Änderungen nur vor: ' +
  'Jede Änderung prüft und gibt ein Mensch frei. Bitte nur Testdaten eingeben.'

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

function Message({ message }: { message: ChatMessage }) {
  const own = message.role === 'user'
  const label = KIND_LABEL[message.kind]
  return (
    <li className={own ? 'ml-8 rounded-lg bg-slate-100 p-3' : 'mr-8 rounded-lg border border-slate-200 bg-white p-3'}>
      <p className="text-xs text-slate-500">
        {own ? 'Du' : 'KI-Assistent'}
        {label !== undefined && ` · ${label}`} · {formatTime(message.created_at)}
      </p>
      <p className="mt-1 text-sm">
        <PlainText text={message.text} />
      </p>
      {message.sources.length > 0 && (
        <ul className="mt-2 text-xs text-slate-600">
          {message.sources.map((source) => (
            <li key={source.label}>
              [<PlainText text={source.label} />] <PlainText text={source.title} />, <PlainText text={source.heading} />
            </li>
          ))}
        </ul>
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
      <Panel title="Unterhaltung">
        <Alert>{query.error?.message ?? 'Die Unterhaltung konnte nicht geladen werden.'}</Alert>
      </Panel>
    )
  }
  return (
    <Panel title="Unterhaltung mit der KI">
      {query.error !== null && <Alert>Nicht aktuell: {query.error.message}</Alert>}
      <Thread conversation={query.data} />
      <Link className="mt-4 inline-block text-sm underline" to="/chat">
        Alle Unterhaltungen
      </Link>
    </Panel>
  )
}

export function ChatPage() {
  const conversations = useConversations()
  const navigate = useNavigate()

  return (
    <>
      <Panel title="Neue Unterhaltung mit der KI">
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
      <Panel title="Deine Unterhaltungen">
        {conversations.error !== null && <Alert>{conversations.error.message}</Alert>}
        {conversations.isPending && <p className="text-sm text-slate-600">Lade …</p>}
        {conversations.data?.length === 0 && <p className="text-sm text-slate-600">Noch keine Unterhaltungen.</p>}
        <ul className="divide-y divide-slate-200">
          {conversations.data?.map((item) => (
            <li key={item.id} className="py-3">
              <Link className="font-medium text-slate-900 underline" to={`/chat/${item.id}`}>
                <PlainText text={item.title} />
              </Link>
              <p className="text-xs text-slate-500">
                {item.channel === 'slack' ? 'Slack' : 'Web'}, zuletzt {formatTime(item.updated_at)}
              </p>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  )
}
