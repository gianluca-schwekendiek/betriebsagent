import { Info, type LucideIcon } from 'lucide-react'
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import type { ActionArgs, TicketArgs } from '../api/client'
import { changeRows } from './actions'
import { revealHidden } from './hidden'
import { FIELD, URGENCY } from './labels'
import { GROUP_ACTION } from './styles'

/** Shows a complete text, never as HTML. Hidden characters are shown as their code. */
export function PlainText({ text }: { text: string }) {
  if (text === '') return <span className="text-muted">(leer)</span>
  return (
    <span className="break-words whitespace-pre-wrap" dir="ltr">
      {revealHidden(text).map((part, index) =>
        part.hidden ? (
          <mark key={index} title="Unsichtbares Zeichen" className="rounded bg-warn text-ground px-1 font-mono text-xs">
            {part.text}
          </mark>
        ) : (
          part.text
        ),
      )}
    </span>
  )
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="py-1">
      <dt className="text-xs font-medium text-muted">{label}</dt>
      <dd className="text-sm text-ink">{children}</dd>
    </div>
  )
}

const FIELDS = ['subject', 'description', 'category', 'urgency', 'contact_id'] as const

function value(args: TicketArgs, field: (typeof FIELDS)[number]): string {
  if (field === 'urgency') return URGENCY[args.urgency]
  return args[field] ?? '(kein Kontakt)'
}

/** All values of a ticket. With `before`, changed values also show the proposed value. */
export function TicketValues({ args, before }: { args: TicketArgs; before?: TicketArgs | undefined }) {
  return (
    <dl>
      {FIELDS.map((field) => {
        const changed = before !== undefined && before[field] !== args[field]
        return (
          <Field key={field} label={changed ? `${FIELD[field]} (geändert)` : FIELD[field]}>
            <PlainText text={value(args, field)} />
            {changed && (
              <span className="mt-1 block text-xs text-muted">
                Vorschlag: <PlainText text={value(before, field)} />
              </span>
            )}
          </Field>
        )
      })}
    </dl>
  )
}

/** All values of an action. With `before`, changed values also show the proposed value. */
export function ActionValues({ args, before }: { args: ActionArgs; before?: ActionArgs | undefined }) {
  if ('subject' in args && !('invoice_id' in args)) {
    const ticket = before !== undefined && 'subject' in before && !('invoice_id' in before) ? before : undefined
    return <TicketValues args={args} before={ticket} />
  }
  const previous =
    before !== undefined && (!('subject' in before) || 'invoice_id' in before) ? new Map(changeRows(before)) : undefined
  return (
    <dl>
      {changeRows(args).map(([label, shown]) => {
        const proposed = previous?.get(label)
        const changed = proposed !== undefined && proposed !== shown
        return (
          <Field key={label} label={changed ? `${label} (geändert)` : label}>
            <PlainText text={shown} />
            {changed && (
              <span className="mt-1 block text-xs text-muted">
                Vorschlag: <PlainText text={proposed} />
              </span>
            )}
          </Field>
        )
      })}
    </dl>
  )
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mx-auto mt-6 w-full max-w-3xl rounded-lg border border-line bg-card p-4 shadow-sm sm:p-6">
      <h2 className="mb-3 text-lg font-semibold text-ink">{title}</h2>
      {children}
    </section>
  )
}

/** Marks answers of the scripted model, so nobody takes them for real ones. */
export function TestDataNote({ model }: { model: string | null }) {
  if (model !== 'scripted') return null
  return (
    <p role="note" className="mb-3 rounded-md bg-warn/10 px-3 py-2 text-sm text-warn">
      Testdaten: Ein fest programmiertes Testmodell hat geantwortet, keine echte KI.
    </p>
  )
}

/** Colour only where it carries meaning (decision 0051): done, waiting, error, in progress, neutral. */
export type Tone = 'ok' | 'warn' | 'err' | 'info' | 'muted'

const TONE: Record<Tone, string> = {
  ok: 'text-ok',
  warn: 'text-warn',
  err: 'text-err',
  info: 'text-info',
  muted: 'text-muted',
}

/** The state of an item as a coloured icon. The text is its name for screen readers and its tooltip. */
export function StatusIcon({ tone, icon: Icon, label }: { tone: Tone; icon: LucideIcon; label: string }) {
  return (
    <span role="img" aria-label={label} title={label} className={`inline-flex shrink-0 items-center ${TONE[tone]}`}>
      <Icon size={17} aria-hidden="true" />
    </span>
  )
}

/** Buttons that belong together, joined into one group (decision 0051); `wide` spreads it over the row. */
export function ButtonGroup({ label, wide = false, children }: { label: string; wide?: boolean; children: ReactNode }) {
  const layout = wide ? 'grid w-full grid-flow-col auto-cols-fr' : 'inline-flex w-fit'
  return (
    <div role="group" aria-label={label} className={`${layout} gap-px overflow-hidden rounded-md bg-line`}>
      {children}
    </div>
  )
}

/**
 * One button of a group. With `pressed` it is a choice: the chosen one is white with black text, the
 * others inverted. Without it, it is an action: inverted, and white on hover.
 */
export function GroupButton({
  pressed,
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { pressed?: boolean }) {
  const look =
    pressed === undefined
      ? GROUP_ACTION
      : pressed
        ? 'bg-ink text-ground'
        : 'bg-raised text-ink hover:bg-field'
  return (
    <button
      type="button"
      aria-pressed={pressed}
      {...props}
      className={`inline-flex items-center justify-center gap-2 disabled:opacity-50 ${look} ${className}`}
    />
  )
}

/** A short visible text, the details behind an info icon; keyboard and screen readers open it too. */
export function InfoTip({ children }: { children: ReactNode }) {
  return (
    <details className="group inline">
      <summary
        aria-label="Mehr dazu"
        title="Mehr dazu"
        className="inline-flex cursor-pointer list-none align-middle text-muted hover:text-ink [&::-webkit-details-marker]:hidden"
      >
        <Info size={15} />
      </summary>
      <span className="mt-1 block rounded-md border border-line bg-raised px-3 py-2 text-xs text-muted">{children}</span>
    </details>
  )
}

/**
 * One entry of a list, like the list of chats (decision 0051): set into the panel without outline or
 * background; it shows as a card on hover and while something in it has the keyboard focus.
 */
export function ListCard({ children }: { children: ReactNode }) {
  return <li className="rounded-lg p-4 hover:bg-raised focus-within:bg-raised">{children}</li>
}
