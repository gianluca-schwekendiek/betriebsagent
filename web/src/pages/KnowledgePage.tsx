import { Alert } from '../components/ui'
import { Panel } from '../work/components'
import { formatTime, syncCode } from '../work/labels'
import { useKnowledgeStatus } from '../work/queries'

const SOURCE: Record<string, string> = { files: 'Dateien', tickets: 'Tickets' }

function count(value: number | null): string {
  return value === null ? '–' : String(value)
}

/** Sources of the knowledge base: last run and its changes, only for management (decision 0040). */
export function KnowledgePage() {
  const sources = useKnowledgeStatus()
  return (
    <Panel title="Wissen">
      {sources.error !== null && <Alert>{sources.error.message}</Alert>}
      {sources.isPending && <p className="text-sm text-slate-600">Lade …</p>}
      {sources.data?.length === 0 && <p className="text-sm text-slate-600">Noch kein Abgleich gelaufen.</p>}
      <ul className="divide-y divide-slate-200">
        {sources.data?.map((source) => (
          <li key={source.source} className="py-3">
            <h3 className="font-medium text-slate-900">{SOURCE[source.source] ?? source.source}</h3>
            <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-slate-700">
              <dt>Dokumente</dt>
              <dd>{source.documents}</dd>
              <dt>Letzter Abgleich</dt>
              <dd>
                {source.last_run_at === null ? '–' : formatTime(source.last_run_at)}, {syncCode(source.code)}
              </dd>
              <dt>Dabei geändert</dt>
              <dd>
                {count(source.updated)} aktualisiert, {count(source.deleted)} gelöscht, {count(source.failed)} fehlgeschlagen
              </dd>
              <dt>Letzter Erfolg</dt>
              <dd>{source.last_success_at === null ? '–' : formatTime(source.last_success_at)}</dd>
            </dl>
          </li>
        ))}
      </ul>
    </Panel>
  )
}
