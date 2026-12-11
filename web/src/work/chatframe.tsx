import { useMutation } from '@tanstack/react-query'
import { ArrowUp, Check, Copy, PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Alert } from '../components/ui'
import { useCopy } from './copy'
import { useModels, useReloadWork } from './queries'

/** Small buttons with only an icon: a tooltip and a name for screen readers (decision 0051). */
const ICON_BUTTON =
  'inline-flex size-8 shrink-0 items-center justify-center rounded-md text-muted hover:bg-raised hover:text-ink disabled:opacity-50'

function readFolded(key: string): boolean {
  try {
    return localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

function writeFolded(key: string, folded: boolean): void {
  try {
    if (folded) localStorage.setItem(key, '1')
    else localStorage.removeItem(key)
  } catch {
    // Without storage, the list opens again with the next page load.
  }
}

/** Whether the list beside a chat is folded away. Kept in this browser only: a yes or no, nothing personal. */
function useFolded(name: string): [boolean, (folded: boolean) => void] {
  const key = `betriebs-agent.folded.${name}`
  const [folded, setFolded] = useState(() => readFolded(key))
  return [
    folded,
    (value) => {
      setFolded(value)
      writeFolded(key, value)
    },
  ]
}

/** A list on the left (about a fifth) and the content on the right, like common AI chats (decision 0051,
 * 07.12.2026). The list folds to a narrow strip and scrolls on its own under the pointer. */
export function SideLayout(props: {
  name: string
  title: string
  /** For example "+ Chat"; folded, only its icon fits. */
  action?: (folded: boolean) => ReactNode
  footer?: ReactNode
  list: ReactNode
  children: ReactNode
}) {
  const [folded, setFolded] = useFolded(props.name)
  const Toggle = folded ? PanelLeftOpen : PanelLeftClose
  const toggle = folded ? `${props.title} einblenden` : `${props.title} ausblenden`
  const columns = folded ? 'lg:grid-cols-[2.5rem_minmax(0,1fr)]' : 'lg:grid-cols-[minmax(13rem,1fr)_minmax(0,4fr)]'
  // On large screens the page reaches down to the footer with the AI notice: the bottom padding of the page is
  // taken back (-mb-6), so the input sits right above the notice (08.12.2026).
  return (
    <div className={`mt-4 grid gap-x-6 gap-y-4 lg:-mb-6 lg:h-[calc(100dvh-3.5rem)] ${columns}`}>
      <aside aria-label={props.title} className="flex min-h-0 flex-col">
        <div className={`flex gap-2 ${folded ? 'flex-row lg:flex-col' : 'items-center'}`}>
          <button
            type="button"
            className={ICON_BUTTON}
            aria-label={toggle}
            title={toggle}
            aria-expanded={!folded}
            onClick={() => setFolded(!folded)}
          >
            <Toggle size={18} strokeWidth={1.8} />
          </button>
          {props.action?.(folded)}
        </div>
        {!folded && (
          <>
            <h2 className="mt-4 mb-1 px-1 text-xs font-medium text-muted">{props.title}</h2>
            <div className="hover-scroll max-h-[40vh] min-h-0 flex-1 lg:max-h-none">{props.list}</div>
            {props.footer}
          </>
        )}
      </aside>
      {/* Below 768 px the bar at the bottom takes 4rem more (11.12.2026). */}
      <div className="flex h-[calc(100dvh-11rem)] min-h-[24rem] min-w-0 flex-col md:h-[calc(100dvh-7rem)] lg:h-auto lg:min-h-0">
        {props.children}
      </div>
    </div>
  )
}

/** Copies one message exactly as it is, hidden characters included (decision 0035, 07.12.2026). */
export function CopyMessage({ text }: { text: string }) {
  const [state, copy] = useCopy(text)
  const label = state === 'copied' ? 'Kopiert' : state === 'failed' ? 'Kopieren nicht möglich' : 'Nachricht kopieren'
  return (
    <button type="button" className={ICON_BUTTON} aria-label={label} title={label} onClick={copy}>
      {state === 'copied' ? <Check size={15} /> : <Copy size={15} />}
    </button>
  )
}

/** The input at the bottom: a calm box with the text, the model and the send button.
 *
 * Enter sends, Shift+Enter starts a new line. The same request ID for every attempt: sending twice never adds a
 * second message or case. Without a choice of models (no real models), the box shows none. */
export function Composer(props: {
  label: string
  placeholder: string
  sendLabel: string
  disabled: boolean
  task: 'triage' | 'support'
  model: string | null
  onModel: (model: string | null) => void
  send: (requestId: string, text: string, model: string | null) => Promise<unknown>
}) {
  const [text, setText] = useState('')
  const [requestId, setRequestId] = useState(() => crypto.randomUUID())
  const field = useRef<HTMLTextAreaElement>(null)
  const models = useModels().data
  const reload = useReloadWork()
  const send = useMutation({
    mutationFn: () => props.send(requestId, text, props.model),
    onSuccess: () => {
      setText('')
      setRequestId(crypto.randomUUID())
    },
    onSettled: reload,
  })

  // The field grows with the text up to a limit, then it scrolls.
  useLayoutEffect(() => {
    const element = field.current
    if (element === null) return
    element.style.height = 'auto'
    if (element.scrollHeight > 0) element.style.height = `${Math.min(element.scrollHeight, 192)}px`
  }, [text])

  const choices = models?.choices ?? []
  return (
    <form
      className="px-2 pt-2"
      onSubmit={(event) => {
        event.preventDefault()
        send.mutate()
      }}
    >
      {/* A hardly visible outline (08.12.2026); keyboard focus makes it a little lighter. */}
      <div className="mx-auto w-full max-w-3xl rounded-2xl border border-line bg-raised px-3 pt-2 pb-1.5 focus-within:border-field/40">
        <label className="block text-sm text-ink">
          <span className="sr-only">{props.label}</span>
          <textarea
            ref={field}
            className="block max-h-48 w-full resize-none bg-transparent px-1 py-1 text-ink outline-none placeholder:text-muted"
            rows={1}
            placeholder={props.placeholder}
            value={text}
            maxLength={10000}
            required
            onChange={(event) => {
              setText(event.target.value)
              // A changed text is a new message.
              setRequestId(crypto.randomUUID())
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                event.currentTarget.form?.requestSubmit()
              }
            }}
          />
        </label>
        <div className="mt-1 flex items-center gap-2">
          {models !== undefined && choices.length > 0 && (
            <label className="text-xs text-muted">
              <span className="sr-only">Modell</span>
              <select
                className="rounded-lg bg-transparent px-2 py-1 text-xs text-muted hover:bg-card hover:text-ink focus-visible:text-ink focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-muted/50"
                value={props.model ?? ''}
                onChange={(event) => props.onModel(event.target.value === '' ? null : event.target.value)}
              >
                <option value="">Standard: {models.defaults[props.task].label}</option>
                {choices.map((choice) => (
                  <option key={choice.id} value={choice.id}>
                    {choice.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button
            type="submit"
            aria-label={props.sendLabel}
            title={props.sendLabel}
            disabled={props.disabled || send.isPending}
            className="ml-auto inline-flex size-8 items-center justify-center rounded-lg bg-ink text-ground hover:bg-muted disabled:opacity-50"
          >
            <ArrowUp size={16} strokeWidth={2.2} />
          </button>
        </div>
      </div>
      {send.isError && (
        <div className="mx-auto mt-2 w-full max-w-3xl">
          <Alert>{send.error.message}</Alert>
        </div>
      )}
    </form>
  )
}
