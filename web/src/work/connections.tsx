import { useMutation } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, Plug, Unplug } from 'lucide-react'
import { useState } from 'react'
import { api, type Connection, type ConnectionTemplate } from '../api/client'
import { useSession } from '../auth/session'
import { Alert, Button } from '../components/ui'
import { InfoTip, ListCard, Panel, StatusIcon } from './components'
import { formatTime } from './labels'
import { useConnections, useConnectionTemplates, useReloadWork } from './queries'
import { INPUT, LABEL, QUIET_BUTTON } from './styles'

const CODE: Record<string, string> = {
  not_registered: 'n8n hat die Pipeline nicht rechtzeitig gestartet',
  test_failed: 'Testabruf fehlgeschlagen: Adresse und Zugangsdaten prüfen',
  n8n_cli_failed: 'n8n konnte die Vorlage nicht übernehmen',
  connect_unreachable: 'Hilfsdienst n8n-connect nicht erreichbar',
  connect_refused: 'Hilfsdienst n8n-connect hat die Anfrage abgelehnt',
}

function ConnectionState({ connection }: { connection: Connection }) {
  if (connection.status === 'connected') return <StatusIcon tone="ok" icon={CircleCheck} label="angeschlossen" />
  if (connection.status === 'disconnected') return <StatusIcon tone="muted" icon={Unplug} label="getrennt" />
  return <StatusIcon tone="err" icon={CircleAlert} label="gestört" />
}

function Disconnect({ system }: { system: string }) {
  const [asking, setAsking] = useState(false)
  const reload = useReloadWork()
  const disconnect = useMutation({ mutationFn: () => api.disconnect(system), onSettled: reload })
  if (!asking) {
    return (
      <button type="button" className={`${QUIET_BUTTON} px-3 py-1 text-xs`} onClick={() => setAsking(true)}>
        <Unplug size={14} />
        Trennen
      </button>
    )
  }
  return (
    <span className="flex items-center gap-2 text-xs">
      Wirklich trennen?
      <button
        type="button"
        className={`${QUIET_BUTTON} px-3 py-1 text-xs`}
        disabled={disconnect.isPending}
        onClick={() => disconnect.mutate()}
      >
        Ja, trennen
      </button>
      <button type="button" className={`${QUIET_BUTTON} px-3 py-1 text-xs`} onClick={() => setAsking(false)}>
        Abbrechen
      </button>
    </span>
  )
}

/** The form keeps the credentials only until it is sent; they never enter the query cache. */
function ConnectForm({ templates }: { templates: ConnectionTemplate[] }) {
  const offered = templates.filter((t) => t.may_connect)
  const [system, setSystem] = useState(offered[0]?.system ?? '')
  const [site, setSite] = useState('')
  const [values, setValues] = useState<Record<string, string>>({})
  const reload = useReloadWork()
  const template = offered.find((t) => t.system === system)
  const connect = useMutation({
    mutationFn: () => api.connect(system, site, values),
    onSettled: async () => {
      setValues({})
      await reload()
    },
  })
  if (template === undefined) return null
  return (
    <form
      aria-label="System anschließen"
      className="mt-4 space-y-3 border-t border-line pt-4"
      onSubmit={(event) => {
        event.preventDefault()
        connect.mutate()
      }}
    >
      <h3 className="text-sm font-semibold">System anschließen</h3>
      <label className={LABEL}>
        Vorlage
        <select
          className={INPUT}
          value={system}
          onChange={(event) => {
            setSystem(event.target.value)
            setValues({})
          }}
        >
          {offered.map((t) => (
            <option key={t.system} value={t.system}>
              {t.label}
            </option>
          ))}
        </select>
      </label>
      <label className={LABEL}>
        {template.site_label}
        <input
          className={INPUT}
          value={site}
          placeholder={template.site_hint}
          onChange={(event) => setSite(event.target.value)}
          required
        />
      </label>
      {template.fields.map((field) => (
        <label key={field.name} className={LABEL}>
          {field.label}
          <input
            className={INPUT}
            type={field.secret ? 'password' : 'text'}
            autoComplete={field.secret ? 'new-password' : 'off'}
            value={values[field.name] ?? ''}
            onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}
            required
          />
        </label>
      ))}
      {connect.isError && <Alert>{connect.error.message}</Alert>}
      {connect.isPending && (
        <p role="status" className="text-sm text-muted">
          Lege die Pipeline in n8n an und teste sie, das dauert bis zu einer Minute …
        </p>
      )}
      <Button small type="submit" disabled={connect.isPending}>
        <Plug size={16} />
        Anschließen
      </Button>
    </form>
  )
}

/** Systems connected from templates (decision 0053): management sees them, admins connect. */
export function ConnectedSystems() {
  const templates = useConnectionTemplates()
  const connections = useConnections()
  const admin = useSession().data?.user?.roles.includes('admin') ?? false
  const label = (system: string) => templates.data?.find((t) => t.system === system)?.label ?? system
  return (
    <Panel title="Angeschlossene Systeme">
      <p className="mb-3 text-sm text-muted">
        Systeme aus geprüften Vorlagen.{' '}
        <InfoTip>
          Die Zugangsdaten gehen beim Anschließen einmal an n8n und werden in der App nicht gespeichert. Anschließen und
          Trennen darf nur die Rolle Admin.
        </InfoTip>
      </p>
      {connections.error !== null && <Alert>{connections.error.message}</Alert>}
      {connections.data?.length === 0 && <p className="text-sm text-muted">Noch kein System angeschlossen.</p>}
      <ul className="space-y-1">
        {connections.data?.map((connection) => (
          <ListCard key={connection.system}>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <ConnectionState connection={connection} />
              <h3 className="min-w-0 flex-1 font-medium text-ink">{label(connection.system)}</h3>
              <span className="text-xs text-muted">{formatTime(connection.changed_at)}</span>
              {admin && connection.status !== 'disconnected' && <Disconnect system={connection.system} />}
            </div>
            <p className="mt-1 text-sm text-muted">
              {connection.site}
              {connection.code !== null && ` · ${CODE[connection.code] ?? connection.code}`}
            </p>
          </ListCard>
        ))}
      </ul>
      {templates.data?.map(
        (t) =>
          t.unavailable !== null && (
            <p key={t.system} className="mt-2 text-xs text-muted">
              {t.label}: {t.unavailable}
            </p>
          ),
      )}
      {templates.data !== undefined && <ConnectForm templates={templates.data} />}
    </Panel>
  )
}
