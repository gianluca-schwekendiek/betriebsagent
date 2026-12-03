import type { ReactNode } from 'react'
import type { ActionArgs, TicketArgs } from '../api/client'
import { changeRows } from './actions'
import { revealHidden } from './hidden'
import { FIELD, URGENCY } from './labels'

/** Shows a complete text, never as HTML. Hidden characters are shown as their code. */
export function PlainText({ text }: { text: string }) {
  if (text === '') return <span className="text-slate-500">(leer)</span>
  return (
    <span className="break-words whitespace-pre-wrap" dir="ltr">
      {revealHidden(text).map((part, index) =>
        part.hidden ? (
          <mark key={index} title="Unsichtbares Zeichen" className="rounded bg-amber-200 px-1 font-mono text-xs">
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
      <dt className="text-xs font-medium text-slate-500">{label}</dt>
      <dd className="text-sm text-slate-900">{children}</dd>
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
              <span className="mt-1 block text-xs text-slate-600">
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
              <span className="mt-1 block text-xs text-slate-600">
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
    <section className="mx-auto mt-6 w-full max-w-3xl rounded-lg border border-slate-200 bg-white p-4 shadow-sm sm:p-6">
      <h2 className="mb-3 text-lg font-semibold text-slate-900">{title}</h2>
      {children}
    </section>
  )
}

/** Marks answers of the scripted model, so nobody takes them for real ones. */
export function TestDataNote({ model }: { model: string | null }) {
  if (model !== 'scripted') return null
  return (
    <p role="note" className="mb-3 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
      Testdaten: Ein fest programmiertes Testmodell hat geantwortet, keine echte KI.
    </p>
  )
}
