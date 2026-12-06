import type { ButtonHTMLAttributes, ReactNode } from 'react'

export function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mx-auto mt-10 w-full max-w-md rounded-lg border border-line bg-card p-6 shadow-sm">
      <h1 className="mb-4 text-xl font-semibold text-ink">{title}</h1>
      {children}
    </section>
  )
}

const BUTTON =
  'inline-flex items-center justify-center gap-2 rounded-md bg-ink text-ground hover:bg-muted disabled:opacity-50'

/** The same look everywhere; `small` for places where a button should be less prominent, for example in the chat. */
export function Button({ small = false, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { small?: boolean }) {
  return <button {...props} className={small ? `${BUTTON} px-3 py-1 text-xs` : `${BUTTON} w-full px-4 py-2`} />
}

export function TextField(props: {
  label: string
  type?: 'text' | 'email' | 'password'
  value: string
  onChange: (value: string) => void
  autoComplete?: string
  inputMode?: 'numeric' | 'text'
}) {
  return (
    <label className="block text-sm text-ink">
      {props.label}
      <input
        className="mt-1 block w-full rounded-md border border-field bg-raised px-3 py-2 text-ink"
        type={props.type ?? 'text'}
        value={props.value}
        onChange={(event) => props.onChange(event.target.value)}
        autoComplete={props.autoComplete}
        inputMode={props.inputMode}
        required
      />
    </label>
  )
}

export function Alert({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-md bg-err/10 px-3 py-2 text-sm text-err">
      {children}
    </p>
  )
}
