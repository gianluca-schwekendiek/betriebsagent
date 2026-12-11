import { useMutation } from '@tanstack/react-query'
import { RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { api, type ConfigEntry } from '../api/client'
import { Alert } from '../components/ui'
import { InfoTip, Panel } from '../work/components'
import { formatTime } from '../work/labels'
import { useConfig, useConfigHistory, useReloadWork } from '../work/queries'
import { FIELD, SMALL_ACTION } from '../work/styles'

const LABEL: Record<string, string> = {
  ticket_system: 'Ticketsystem',
  ticket_assignees: 'Zuständige für Tickets (mock-tickets)',
  ticket_assignees_jira: 'Zuständige für Tickets (Jira)',
  ticket_assignees_zammad: 'Zuständige für Tickets (Zammad)',
  crm_system: 'CRM',
  erp_system: 'ERP',
  accounting_system: 'Buchhaltung',
  mail_system: 'Postfach des Agenten',
  invoice_accounts_lexware: 'Konten für Lexware Office',
  agent_daily_cost_limit_usd: 'Tagesgrenze der Modellkosten (USD)',
  eur_per_usd: 'Kurs: Euro je US-Dollar',
  chat_history_messages: 'Chat-Verlauf: Anzahl Nachrichten',
  chat_history_chars: 'Chat-Verlauf: Zeichen',
  retention_days: 'Löschfrist abgeschlossener Vorgänge (Tage)',
  retention_days_articles: 'Löschfrist alter Artikelstände und archivierter Artikel (Tage)',
  retention_days_settings_history: 'Löschfrist dieses Verlaufs (Tage)',
  retention_days_mails: 'Löschfrist abgeschlossener Mail-Vorgänge (Tage)',
}

const HELP: Record<string, string> = {
  eur_per_usd:
    'Für die Anzeige der Modellkosten in Euro auf der Startseite, zum Beispiel der Referenzkurs der EZB. Leer: Kosten nur in US-Dollar.',
  ticket_assignees: 'Jede Person als Name=ID, durch Kommas getrennt. Leer: das Team des Testsystems.',
  ticket_assignees_jira: 'Jede Person als Name=ID mit der Account-ID aus Jira, durch Kommas getrennt. Leer: niemand.',
  ticket_assignees_zammad:
    'Jede Person als Name=ID mit der Nummer des Kontos in Zammad (ab 2), durch Kommas getrennt. Leer: niemand.',
  crm_system: 'Lieferanten und Kunden für Rechnungsprüfung und Chat. Wählbar sind angeschlossene Systeme (Seite Pipelines).',
  erp_system: 'Bestellungen für die Rechnungsprüfung. Wählbar sind angeschlossene Systeme (Seite Pipelines).',
  accounting_system: 'Hierhin gehen neue Buchungen. Wählbar sind angeschlossene Systeme (Seite Pipelines).',
  mail_system: 'Eingang der Rechnungen und Entwürfe der Rückfragen. Wählbar sind angeschlossene Systeme (Seite Pipelines).',
  invoice_accounts_lexware:
    'Jedes Konto als Kontonummer=Kategorie-ID aus Lexware, durch Kommas getrennt. In Lexware lassen sich nur zugeordnete Konten buchen.',
  agent_daily_cost_limit_usd: 'Mit echten Modellen ein Betrag über 0. Gilt sofort, auch für laufende Vorgänge.',
  chat_history_messages: '0 schaltet den Verlauf ab. Gilt für neue Nachrichten.',
  chat_history_chars: 'Gilt für neue Nachrichten.',
  retention_days: 'Leer schaltet die automatische Löschung ab. Gilt ab dem nächsten Tageslauf.',
  retention_days_articles:
    'Die aktuelle Fassung jedes Artikels bleibt; ältere gehen nach der Frist, archivierte Artikel ganz. Leer: aus.',
  retention_days_settings_history: 'Einträge im Verlauf unten, älter als die Frist, gehen. Leer: aus.',
}

// The systems of each kind (decisions 0030, 0053, 0055).
const SYSTEMS: Record<string, string[]> = {
  ticket_system: ['mock-tickets', 'jira', 'zammad'],
  crm_system: ['mock-crm', 'hubspot'],
  erp_system: ['mock-erp', 'erpnext'],
  accounting_system: ['mock-accounting', 'lexware'],
  mail_system: ['mock-mail', 'gmail', 'imap'],
}
// Kinds that approvals write to: a switch leaves their open approvals at the old system.
const WRITTEN_TO = new Set(['ticket_system', 'accounting_system', 'mail_system'])
const TEXT_KEYS = new Set(['ticket_assignees', 'ticket_assignees_jira', 'ticket_assignees_zammad', 'invoice_accounts_lexware'])
const TASK: Record<string, string> = {
  support: 'Testanfragen',
  triage: 'Ticket-Triage',
  invoice: 'Eingangsrechnungen',
  phone: 'Telefon',
  mail: 'Mail-Antworten',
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
  const systems = SYSTEMS[entry.key]
  const switching = WRITTEN_TO.has(entry.key) && value !== entry.value
  const blocked = openApprovals[entry.value] ?? 0
  const error = save.error ?? reset.error
  return (
    // Without a card of its own: each setting stands flush with the heading of the page.
    <li className="space-y-2 py-3">
      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault()
          save.mutate()
        }}
      >
        <div>
          <label htmlFor={id} className="font-medium text-ink">
            {labelOf(entry.key)}
          </label>
          {HELP[entry.key] !== undefined && (
            <>
              {' '}
              <InfoTip>{HELP[entry.key]}</InfoTip>
            </>
          )}
        </div>
        {systems !== undefined ? (
          <select
            id={id}
            className={FIELD}
            value={value}
            onChange={(event) => setValue(event.target.value)}
          >
            {/* Only a system that is set up can be chosen; the server checks it again (decisions 0030, 0053, 0055). */}
            {systems.map((system) => (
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
            inputMode={TEXT_KEYS.has(entry.key) ? 'text' : 'decimal'}
          />
        )}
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
          <button
            type="submit"
            className={SMALL_ACTION}
            disabled={value === entry.value || (switching && !confirmed) || save.isPending}
          >
            Speichern
          </button>
          {entry.changed && entry.start_value !== null && (
            <button type="button" className={SMALL_ACTION} disabled={reset.isPending} onClick={() => reset.mutate()}>
              <RotateCcw size={13} />
              Zurücksetzen auf {shown(entry.start_value)}
            </button>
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

// The newest changes first; more on request, so the page stays short.
const HISTORY_STEP = 20

function History() {
  const history = useConfigHistory()
  const [shownCount, setShownCount] = useState(HISTORY_STEP)
  if (history.error !== null) return <Alert>{history.error.message}</Alert>
  if (history.data === undefined) return <p className="text-sm text-muted">Lade …</p>
  if (history.data.length === 0) return <p className="text-sm text-muted">Noch keine Änderung.</p>
  const rest = history.data.length - shownCount
  return (
    <>
    <ul className="divide-y divide-line text-sm text-ink">
      {history.data.slice(0, shownCount).map((change) => (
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
    {rest > 0 && (
      <button type="button" className={`${SMALL_ACTION} mt-3`} onClick={() => setShownCount(shownCount + HISTORY_STEP)}>
        Mehr laden ({rest} weitere)
      </button>
    )}
    </>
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
        <ul className="mt-1">
          {config.data?.entries.map((entry) => (
            // A new key after every change: the field starts again from the stored value.
            <Setting
              key={`${entry.key}:${entry.value}`}
              entry={entry}
              openApprovals={config.data.open_approvals}
              usable={entry.key === 'ticket_system' ? config.data.usable_ticket_systems : config.data.usable_systems}
            />
          ))}
        </ul>
      </Panel>
      {config.data !== undefined && (
        <Panel title="Nur zur Ansicht">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-ink">
            <dt>Modellmodus</dt>
            <dd>{config.data.info.model_mode}</dd>
            <dt>Region Bedrock</dt>
            <dd>{config.data.info.region}</dd>
            <dt>Projekt Vertex AI</dt>
            <dd className="break-all">{config.data.info.vertex_project || 'nicht gesetzt'}</dd>
            <dt>Ort Vertex AI</dt>
            <dd>{config.data.info.vertex_location}</dd>
            {Object.entries(config.data.info.models).map(([task, model]) => (
              <div key={task} className="contents">
                <dt>{TASK[task] ?? task}</dt>
                <dd className="break-all" title={model}>
                  {config.data.info.model_labels[task] ?? model}
                </dd>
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
