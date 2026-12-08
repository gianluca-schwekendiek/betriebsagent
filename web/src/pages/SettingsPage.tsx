import { useMutation } from '@tanstack/react-query'
import { RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { api, type ConfigEntry } from '../api/client'
import { Alert, Button } from '../components/ui'
import { InfoTip, Panel } from '../work/components'
import { formatTime } from '../work/labels'
import { useConfig, useConfigHistory, useReloadWork } from '../work/queries'
import { FIELD } from '../work/styles'

const LABEL: Record<string, string> = {
  ticket_system: 'Ticketsystem',
  ticket_assignees: 'Zuständige für Tickets (mock-tickets)',
  ticket_assignees_jira: 'Zuständige für Tickets (Jira)',
  ticket_assignees_zammad: 'Zuständige für Tickets (Zammad)',
  agent_daily_cost_limit_usd: 'Tagesgrenze der Modellkosten (USD)',
  chat_history_messages: 'Chat-Verlauf: Anzahl Nachrichten',
  chat_history_chars: 'Chat-Verlauf: Zeichen',
  retention_days: 'Löschfrist abgeschlossener Vorgänge (Tage)',
  retention_days_articles: 'Löschfrist alter Artikelstände und archivierter Artikel (Tage)',
  retention_days_settings_history: 'Löschfrist dieses Verlaufs (Tage)',
}

const HELP: Record<string, string> = {
  ticket_assignees: 'Jede Person als Name=ID, durch Kommas getrennt. Leer: das Team des Testsystems.',
  ticket_assignees_jira: 'Jede Person als Name=ID mit der Account-ID aus Jira, durch Kommas getrennt. Leer: niemand.',
  ticket_assignees_zammad:
    'Jede Person als Name=ID mit der Nummer des Kontos in Zammad (ab 2), durch Kommas getrennt. Leer: niemand.',
  agent_daily_cost_limit_usd: 'Mit echten Modellen ein Betrag über 0. Gilt sofort, auch für laufende Vorgänge.',
  chat_history_messages: '0 schaltet den Verlauf ab. Gilt für neue Nachrichten.',
  chat_history_chars: 'Gilt für neue Nachrichten.',
  retention_days: 'Leer schaltet die automatische Löschung ab. Gilt ab dem nächsten Tageslauf.',
  retention_days_articles:
    'Die aktuelle Fassung jedes Artikels bleibt; ältere gehen nach der Frist, archivierte Artikel ganz. Leer: aus.',
  retention_days_settings_history: 'Einträge im Verlauf unten, älter als die Frist, gehen. Leer: aus.',
}

const TICKET_SYSTEMS = ['mock-tickets', 'jira', 'zammad']
const TASK: Record<string, string> = {
  support: 'Testanfragen',
  triage: 'Ticket-Triage',
  invoice: 'Eingangsrechnungen',
  phone: 'Telefon',
}

function shown(value: string): string {
  return value === '' ? 'leer' : value
}

function labelOf(key: string): string {
  return LABEL[key] ?? key
}

function Setting({
  entry,
  openApprovals,
  usable,
}: {
  entry: ConfigEntry
  openApprovals: Record<string, number>
  usable: string[]
}) {
  const [value, setValue] = useState(entry.value)
  const [confirmed, setConfirmed] = useState(false)
  const reload = useReloadWork()
  // The value the page showed: if someone changed it meanwhile, the server refuses (409).
  const save = useMutation({ mutationFn: () => api.setConfig(entry.key, value, entry.value), onSettled: reload })
  const reset = useMutation({ mutationFn: () => api.resetConfig(entry.key, entry.value), onSettled: reload })
  const id = `setting-${entry.key}`
  const switching = entry.key === 'ticket_system' && value !== entry.value
  const blocked = openApprovals[entry.value] ?? 0
  const error = save.error ?? reset.error
  return (
    <li className="space-y-2 rounded-lg border border-line bg-raised/60 p-4">
      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault()
          save.mutate()
        }}
      >
        <label htmlFor={id} className="block font-medium text-ink">
          {labelOf(entry.key)}
        </label>
        {entry.key === 'ticket_system' ? (
          <select
            id={id}
            className={FIELD}
            value={value}
            onChange={(event) => setValue(event.target.value)}
          >
            {/* Only a system that is set up can be chosen; the server checks it again (decisions 0030, 0053). */}
            {TICKET_SYSTEMS.map((system) => (
              <option key={system} value={system} disabled={system !== entry.value && !usable.includes(system)}>
                {usable.includes(system) ? system : `${system} (nicht angeschlossen)`}
              </option>
            ))}
          </select>
        ) : (
          <input
            id={id}
            className={FIELD}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            inputMode={entry.key.startsWith('ticket_assignees') ? 'text' : 'decimal'}
          />
        )}
        {HELP[entry.key] !== undefined && <InfoTip>{HELP[entry.key]}</InfoTip>}
        {switching && (
          <div className="space-y-1 rounded-md bg-warn/10 px-3 py-2 text-sm text-warn">
            <p>
              Offene Freigaben für {entry.value}: {blocked}. Sie bleiben bei {entry.value} und lassen sich freigeben und
              ausführen, solange {entry.value} angeschlossen ist. Neue Vorschläge gehen an {value}.
            </p>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
              Wechsel bestätigen
            </label>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
          <Button small type="submit" disabled={value === entry.value || (switching && !confirmed) || save.isPending}>
            Speichern
          </Button>
          {entry.changed && entry.start_value !== null && (
            <Button small type="button" disabled={reset.isPending} onClick={() => reset.mutate()}>
              <RotateCcw size={13} />
              Zurücksetzen auf {shown(entry.start_value)}
            </Button>
          )}
          {entry.changed && entry.changed_at !== null && (
            <span>
              Geändert {formatTime(entry.changed_at)}
              {entry.changed_by_name !== null && ` von ${entry.changed_by_name}`}
            </span>
          )}
          {!entry.changed && entry.start_value !== null && <span>Startwert aus der Konfiguration</span>}
        </div>
      </form>
      {error !== null && <Alert>{error.message}</Alert>}
    </li>
  )
}

function History() {
  const history = useConfigHistory()
  if (history.error !== null) return <Alert>{history.error.message}</Alert>
  if (history.data === undefined) return <p className="text-sm text-muted">Lade …</p>
  if (history.data.length === 0) return <p className="text-sm text-muted">Noch keine Änderung.</p>
  return (
    <ul className="divide-y divide-line text-sm text-ink">
      {history.data.map((change) => (
        <li key={change.id} className="py-2">
          <span className="font-medium text-ink">{labelOf(change.key)}</span>:{' '}
          {change.action === 'reset' ? 'zurückgesetzt' : 'geändert'} von {shown(change.old_value)} auf{' '}
          {shown(change.new_value)}
          <span className="block text-xs text-muted">
            {formatTime(change.changed_at)}
            {` · ${change.changed_by_name ?? 'Kommandozeile'}`}
          </span>
        </li>
      ))}
    </ul>
  )
}

/** Operating values for admins (decisions 0034, 0046): they apply without a restart. */
export function SettingsPage() {
  const config = useConfig()
  return (
    <>
      <Panel title="Einstellungen">
        <p className="text-sm text-muted">
          Änderungen gelten sofort, ohne Neustart.{' '}
          <InfoTip>Der Startwert kommt aus der Konfiguration des Servers; „Zurücksetzen“ führt zu ihm zurück.</InfoTip>
        </p>
        {config.error !== null && <Alert>{config.error.message}</Alert>}
        {config.isPending && <p className="text-sm text-muted">Lade …</p>}
        <ul className="mt-3 space-y-2">
          {config.data?.entries.map((entry) => (
            // A new key after every change: the field starts again from the stored value.
            <Setting
              key={`${entry.key}:${entry.value}`}
              entry={entry}
              openApprovals={config.data.open_approvals}
              usable={config.data.usable_ticket_systems}
            />
          ))}
        </ul>
      </Panel>
      {config.data !== undefined && (
        <Panel title="Nur zur Ansicht">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-ink">
            <dt>Modellmodus</dt>
            <dd>{config.data.info.model_mode}</dd>
            <dt>Region</dt>
            <dd>{config.data.info.region}</dd>
            {Object.entries(config.data.info.models).map(([task, model]) => (
              <div key={task} className="contents">
                <dt>{TASK[task] ?? task}</dt>
                <dd className="break-all">{model}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 text-xs text-muted">Diese Werte ändern sich nur mit einem Neustart.</p>
        </Panel>
      )}
      <Panel title="Verlauf">
        <History />
      </Panel>
    </>
  )
}
