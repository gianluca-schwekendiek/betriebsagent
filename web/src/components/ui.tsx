import type { ButtonHTMLAttributes, ReactNode } from 'react'

export function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mx-auto mt-10 w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
      <h1 className="mb-4 text-xl font-semibold text-slate-900">{title}</h1>
      {children}
    </section>
  )
}

const BUTTON = 'rounded-md bg-slate-900 text-white hover:bg-slate-700 disabled:opacity-50'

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
    <label className="block text-sm text-slate-700">
      {props.label}
      <input
        className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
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
    <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">
      {children}
    </p>
  )
}
