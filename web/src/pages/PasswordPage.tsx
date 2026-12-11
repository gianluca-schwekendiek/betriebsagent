import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api } from '../api/client'
import { Alert, TextField } from '../components/ui'
import { Panel } from '../work/components'
import { SMALL_ACTION } from '../work/styles'

// The rules of the server (app/auth/passwords.py); it checks them again.
const MIN_LENGTH = 12
const MAX_LENGTH = 128

/**
 * The own password (11.12.2026): the current one confirms the change. Afterwards every other session
 * of the person ends; this one stays.
 */
export function PasswordPage() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const change = useMutation({
    mutationFn: () => api.changePassword(current, next),
    onSuccess: () => {
      setCurrent('')
      setNext('')
      setRepeat('')
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (next.length < MIN_LENGTH || next.length > MAX_LENGTH) {
      setProblem(`Das neue Passwort muss ${String(MIN_LENGTH)} bis ${String(MAX_LENGTH)} Zeichen lang sein.`)
      return
    }
    if (next !== repeat) {
      setProblem('Die beiden neuen Passwörter stimmen nicht überein.')
      return
    }
    setProblem(null)
    change.mutate()
  }
  return (
    <Panel title="Passwort ändern">
      <form className="max-w-md space-y-3" onSubmit={submit}>
        <TextField label="Bisheriges Passwort" type="password" value={current} onChange={setCurrent} autoComplete="current-password" />
        <TextField label="Neues Passwort" type="password" value={next} onChange={setNext} autoComplete="new-password" />
        <TextField
          label="Neues Passwort wiederholen"
          type="password"
          value={repeat}
          onChange={setRepeat}
          autoComplete="new-password"
        />
        <p className="text-xs text-muted">
          {MIN_LENGTH} bis {MAX_LENGTH} Zeichen. Danach endet jede andere Anmeldung, zum Beispiel am Handy; diese bleibt.
        </p>
        {problem !== null && <Alert>{problem}</Alert>}
        {change.isError && <Alert>{change.error.message}</Alert>}
        {change.isSuccess && (
          <p role="status" className="rounded-md bg-ok/10 px-3 py-2 text-sm text-ok">
            Passwort geändert. Andere Anmeldungen sind beendet.
          </p>
        )}
        <button type="submit" className={SMALL_ACTION} disabled={change.isPending}>
          Passwort ändern
        </button>
      </form>
    </Panel>
  )
}
