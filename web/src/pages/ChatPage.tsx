import { useMutation } from '@tanstack/react-query'
import { ArrowRight, MessageSquarePlus } from 'lucide-react'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, type ChatMessage, type Conversation, type ConversationSummary, type LinkCode } from '../api/client'
import { Alert, Button } from '../components/ui'
import { Composer, CopyMessage, SideLayout } from '../work/chatframe'
import { ActionValues, Panel, PlainText } from '../work/components'
import { DecisionControls } from '../work/decision'
import { documentPath } from '../work/knowledge'
import { APPROVAL_STATUS, formatTime } from '../work/labels'
import { MarkdownText } from '../work/markdown'
import { modelLabel } from '../work/models'
import { useApproval, useConversation, useConversations, useModels, useReloadWork, useSlackLink } from '../work/queries'
import { GROUP_ACTION } from '../work/styles'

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

/** "→ Freigabe", the way to the approval page (08.12.2026): inside the approval it looks like its buttons,
 * elsewhere like an entry of "Deine Chats", without underline. */
function ApprovalLink({ id, quiet = false }: { id: string; quiet?: boolean }) {
  const look = quiet ? '-ml-3 px-3 py-2 text-sm text-ink hover:bg-raised' : `px-3 py-1 text-xs ${GROUP_ACTION}`
  return (
    <Link to={`/freigaben/${id}`} className={`inline-flex shrink-0 items-center gap-2 rounded-md ${look}`}>
      <ArrowRight size={16} />
      Freigabe
    </Link>
  )
}

/** Decide on a proposal right in the chat: the values and the reason first, then the same buttons as on the
 * approval page, with "→ Freigabe" among them. Without the approval (not loaded, no access), only that link
 * remains. */
function ProposalDecision({ approvalId }: { approvalId: string }) {
  const { data: approval } = useApproval(approvalId)
  if (approval === undefined) {
    return (
      <div className="mt-2">
        <ApprovalLink id={approvalId} quiet />
      </div>
    )
  }

  return (
    <div className="mt-3 rounded-xl bg-raised/60 p-3">
      <h3 className="text-sm font-semibold">
        {approval.approved_args === null ? 'Vorgeschlagene Werte' : 'Freigegebene Werte'}
      </h3>
      <ActionValues args={approval.approved_args ?? approval.proposed_args} before={approval.proposed_args} />
      <h3 className="mt-3 text-sm font-semibold">Begründung der KI (ungeprüft)</h3>
      <p className="text-sm">
        <PlainText text={approval.reason} />
      </p>
      {approval.status !== 'pending' ? (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p className="min-w-0 flex-1 text-sm font-semibold">
            {APPROVAL_STATUS[approval.status]}
            {approval.decided_by !== null && ` von ${approval.decided_by}`}
            {approval.decided_at !== null && `, ${formatTime(approval.decided_at)}`}
          </p>
          <ApprovalLink id={approval.id} />
        </div>
      ) : approval.can_decide ? (
        <DecisionControls key={approval.id} approval={approval} small openHref={`/freigaben/${approval.id}`} />
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p className="min-w-0 flex-1 text-sm text-ink">Mit deiner Rolle kannst du hier nicht entscheiden.</p>
          <ApprovalLink id={approval.id} />
        </div>
      )}
    </div>
  )
}

/** Copy sits under every message; it shows on hover or focus, on touch screens always. */
function MessageTools({ text, own }: { text: string; own: boolean }) {
  return (
    <div
      className={`mt-1 flex opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 motion-reduce:transition-none [@media(hover:none)]:opacity-100 ${own ? 'justify-end' : ''}`}
    >
      <CopyMessage text={text} />
    </div>
  )
}

/** Messages without frames or lines (decision 0051, 07.12.2026): the person's message as a calm bubble on the
 * right, the AI's text directly in the window. `model` is the name of the model that wrote it. */
function Message({ message, model }: { message: ChatMessage; model: string | null }) {
  const own = message.role === 'user'
  const label = KIND_LABEL[message.kind]
  return (
    <li className={`group flex flex-col ${own ? 'items-end' : 'items-start'}`}>
      <p className="mb-1 text-xs text-muted">
        {own ? 'Du' : 'KI-Assistent'}
        {model !== null && ` · ${model}`}
        {label !== undefined && ` · ${label}`} · {formatTime(message.created_at)}
      </p>
      <div className={own ? 'max-w-[80%] rounded-2xl bg-raised px-4 py-2.5' : 'w-full'}>
        {/* Only answers of the model are Markdown; own messages and fixed texts are shown as they are. */}
        {message.role === 'agent' && message.kind === 'answer' ? (
          <MarkdownText text={message.text} />
        ) : (
          <p className="text-sm">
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
        {message.approval_id !== null &&
          (message.kind === 'proposal' ? (
            <ProposalDecision approvalId={message.approval_id} />
          ) : (
            // For example "Erledigt": the way to the approval as a plain button (08.12.2026).
            <div className="mt-1">
              <ApprovalLink id={message.approval_id} quiet />
            </div>
          ))}
      </div>
      <MessageTools text={message.text} own={own} />
    </li>
  )
}

/** The right side: a quiet title, the history in the middle and the input at the bottom, without frames. */
function ThreadFrame({ title, children, form }: { title: string; children: ReactNode; form: ReactNode }) {
  return (
    <section className="flex min-h-0 flex-1 flex-col">
      <header className="flex flex-wrap items-baseline gap-3 px-1 pb-2">
        <h1 className="min-w-0 flex-1 truncate text-base font-semibold">{title}</h1>
        <span className="text-xs text-muted">Hier antwortet eine KI</span>
      </header>
      {/* Newest at the bottom; older messages scroll up and fade out under the title (decision 0051). */}
      <div className="fade-top flex min-h-0 flex-1 flex-col-reverse overflow-y-auto">
        <div className="mx-auto w-full max-w-3xl px-2 pt-16 pb-4">{children}</div>
      </div>
      {form}
    </section>
  )
}

function Thread({ conversation }: { conversation: Conversation }) {
  // The choice stays with the chat on the server; the box starts from there (decision 0054).
  const [model, setModel] = useState(conversation.model)
  const models = useModels().data
  return (
    <ThreadFrame
      title={conversation.title}
      form={
        <Composer
          label="Nachricht"
          placeholder="Nachricht …"
          sendLabel="Senden"
          disabled={conversation.busy}
          task="triage"
          model={model}
          onModel={setModel}
          send={(requestId, text, chosen) => api.postMessage(conversation.id, requestId, text, chosen)}
        />
      }
    >
      <ol className="flex flex-col gap-5">
        {conversation.messages.map((message) => (
          <Message
            key={message.id}
            message={message}
            model={message.model === null ? null : modelLabel(models, message.model)}
          />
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
        <Thread key={query.data.id} conversation={query.data} />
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
    <>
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
    </>
  )
}

/** "+ Chat" in the size and shape of a small button (decision 0051); folded, only the icon. The name stays for
 * screen readers. */
function NewChatLink({ folded }: { folded: boolean }) {
  return (
    <Link
      to="/chat"
      aria-label="Neuer Chat"
      title="Neuer Chat"
      className={`inline-flex items-center justify-center gap-2 rounded-md bg-ink py-1.5 text-xs text-ground hover:bg-muted ${folded ? 'size-8' : 'px-3'}`}
    >
      <MessageSquarePlus size={16} />
      {!folded && 'Chat'}
    </Link>
  )
}

/** The list of chats on the left, the chat on the right (decision 0051, 07.12.2026). */
function ChatLayout({ current, children }: { current?: string | undefined; children: ReactNode }) {
  return (
    <SideLayout
      name="chats"
      title="Deine Chats"
      action={(folded) => <NewChatLink folded={folded} />}
      list={<ChatList current={current} />}
      footer={<SlackPanel />}
    >
      {children}
    </SideLayout>
  )
}

export function ChatPage() {
  const navigate = useNavigate()
  const [model, setModel] = useState<string | null>(null)
  return (
    <ChatLayout>
      <ThreadFrame
        title="Neuer Chat mit der KI"
        form={
          <Composer
            label="Dein Anliegen"
            placeholder="Dein Anliegen …"
            sendLabel="Senden"
            disabled={false}
            task="triage"
            model={model}
            onModel={setModel}
            send={async (requestId, text, chosen) => {
              const started = await api.startConversation(requestId, text, chosen)
              await navigate(`/chat/${started.id}`)
            }}
          />
        }
      >
        <p className="text-sm text-ink">{AI_HINT}</p>
      </ThreadFrame>
    </ChatLayout>
  )
}
