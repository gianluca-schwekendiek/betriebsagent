import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import { SESSION_KEY } from '../auth/session'
import { Alert, Button, Card, TextField } from '../components/ui'

export function TotpSetupPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [code, setCode] = useState('')
  const [setupCode, setSetupCode] = useState('')
  const setup = useMutation({ mutationFn: () => api.startTotpSetup(setupCode) })
  const confirm = useMutation({ mutationFn: () => api.confirmTotp(code) })

  if (confirm.isSuccess) {
    return (
      <Card title="Wiederherstellungscodes">
        <p className="mb-3 text-sm text-slate-700">
          Bewahre diese Codes sicher auf. Jeder Code gilt einmal, falls du keinen Zugriff auf die App hast.
        </p>
        <ul className="mb-4 grid grid-cols-2 gap-2 font-mono text-sm">
          {confirm.data.recovery_codes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
        <Button
          onClick={() => {
            void queryClient
              .invalidateQueries({ queryKey: SESSION_KEY, refetchType: 'all' })
              .then(() => navigate('/', { replace: true }))
          }}
        >
          Weiter zur Startseite
        </Button>
      </Card>
    )
  }

  return (
    <Card title="Zweiten Faktor einrichten">
      {setup.data === undefined ? (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            setup.mutate()
          }}
        >
          <p className="text-sm text-slate-700">
            Für die Anmeldung brauchst du eine Authenticator-App (TOTP). Gib den Einrichtungscode ein, den du
            getrennt vom Passwort bekommen hast, um den QR-Code zu sehen.
          </p>
          <TextField label="Einrichtungscode" autoComplete="off" value={setupCode} onChange={setSetupCode} />
          {setup.isError && <Alert>{setup.error.message}</Alert>}
          <Button type="submit" disabled={setup.isPending}>
            Einrichtung starten
          </Button>
        </form>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            confirm.mutate()
          }}
        >
          <img src={setup.data.qr_svg_data_uri} alt="QR-Code für die Authenticator-App" className="mx-auto" />
          <p className="break-all text-center font-mono text-xs text-slate-600">{setup.data.secret}</p>
          <TextField
            label="Code aus der App"
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={setCode}
          />
          {confirm.isError && <Alert>{confirm.error.message}</Alert>}
          <Button type="submit" disabled={confirm.isPending}>
            Bestätigen
          </Button>
        </form>
      )}
    </Card>
  )
}
