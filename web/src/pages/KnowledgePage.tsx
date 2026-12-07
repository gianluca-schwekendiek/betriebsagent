import { BookPlus, CircleAlert, CircleCheck, Search } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import type { KnowledgeList } from '../api/client'
import { useSession } from '../auth/session'
import { Alert } from '../components/ui'
import { InfoTip, ListCard, Panel, PlainText, StatusIcon } from '../work/components'
import { accessLabel, documentPath, SOURCE_LABEL } from '../work/knowledge'
import { formatTime, syncCode } from '../work/labels'
import { useKnowledgeDocuments, useKnowledgeStatus } from '../work/queries'
import { QUIET_BUTTON } from '../work/styles'

function count(value: number | null): string {
  return value === null ? '–' : String(value)
}

function Overview({ overview }: { overview: KnowledgeList['overview'] }) {
  const tiles = [
    { label: 'Öffentlich', value: overview.public },
    { label: 'Support', value: overview.support },
    { label: 'Finanzen', value: overview.finance },
    { label: 'Nur Leitung', value: overview.management_only },
  ]
  return (
    <div>
      <ul aria-label="Übersicht" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {tiles.map((tile) => (
          <li key={tile.label} className="rounded-lg border border-line bg-raised/60 px-3 py-2">
            <span className="block text-xs text-muted">{tile.label}</span>
            <span className="text-lg font-semibold text-ink">{tile.value}</span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-muted">
        {overview.total} Dokumente für dich sichtbar; eines kann in mehreren Bereichen zählen.
      </p>
    </div>
  )
}

/** The sync of each source, only for management (decision 0040); the server refuses it to others. */
function SyncStatus() {
  const sources = useKnowledgeStatus()
  return (
    <Panel title="Abgleich der Quellen">
      {sources.error !== null && <Alert>{sources.error.message}</Alert>}
      {sources.isPending && <p className="text-sm text-muted">Lade …</p>}
      {sources.data?.length === 0 && <p className="text-sm text-muted">Noch kein Abgleich gelaufen.</p>}
      <ul className="space-y-1">
        {sources.data?.map((source) => (
          <ListCard key={source.source}>
            <div className="flex items-center gap-2">
              <h3 className="flex-1 font-medium text-ink">{SOURCE_LABEL[source.source] ?? source.source}</h3>
              {source.code === null ? (
                <StatusIcon tone="ok" icon={CircleCheck} label="in Ordnung" />
              ) : (
                <StatusIcon tone="err" icon={CircleAlert} label="gestört" />
              )}
            </div>
            <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-ink">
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
          </ListCard>
        ))}
      </ul>
    </Panel>
  )
}

/** The knowledge everyone may read by their rights, articles editable (decision 0047). */
export function KnowledgePage() {
  const [input, setInput] = useState('')
  const [query, setQuery] = useState('')
  const [source, setSource] = useState('')
  const list = useKnowledgeDocuments(query, source)
  const management = useSession().data?.user?.roles.includes('management') ?? false
  return (
    <>
      <Panel title="Wissen">
        <p className="mb-3 text-sm text-muted">
          Was der Agent für seine Antworten nutzt, soweit du es lesen darfst.{' '}
          <InfoTip>
            Artikel lassen sich hier bearbeiten; Dateien und Tickets kommen aus ihren Quellen und sind nur lesbar.
          </InfoTip>
        </p>
        {list.error !== null && <Alert>{list.error.message}</Alert>}
        {list.data !== undefined && <Overview overview={list.data.overview} />}
        <form
          className="mt-4 flex flex-wrap items-center gap-2"
          role="search"
          onSubmit={(event) => {
            event.preventDefault()
            setQuery(input.trim())
          }}
        >
          {/* One row of the same height, without outlines; the names stay for screen readers. */}
          <label className="relative block min-w-48 flex-1">
            <span className="sr-only">Suche in Titel und Text</span>
            <Search
              aria-hidden="true"
              size={16}
              className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted"
            />
            <input
              className="block h-9 w-full rounded-md bg-raised pr-3 pl-9 text-sm text-ink placeholder:text-muted"
              placeholder="Suchen in Titel und Text"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              maxLength={200}
            />
          </label>
          <label className="block">
            <span className="sr-only">Quelle</span>
            <select
              className="block h-9 rounded-md bg-raised px-3 text-sm text-ink"
              value={source}
              onChange={(event) => setSource(event.target.value)}
            >
              <option value="">Alle Quellen</option>
              {Object.entries(SOURCE_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            aria-label="Suchen"
            title="Suchen"
            className="inline-flex size-9 items-center justify-center rounded-md bg-ink text-ground hover:bg-muted"
          >
            <Search size={16} />
          </button>
          {list.data?.may_create === true && (
            <Link
              to="/wissen/neu"
              aria-label="Neuer Artikel"
              className={`${QUIET_BUTTON} h-9 px-3 text-sm`}
            >
              <BookPlus size={16} />
              Artikel
            </Link>
          )}
        </form>
        {list.isPending && <p className="mt-3 text-sm text-muted">Lade …</p>}
        {list.data?.documents.length === 0 && <p className="mt-3 text-sm text-muted">Nichts gefunden.</p>}
        <ul aria-label="Dokumente" className="mt-3 space-y-1">
          {list.data?.documents.map((doc) => (
            <ListCard key={`${doc.source}/${doc.external_id}`}>
              <Link to={documentPath(doc.source, doc.external_id)} className="font-medium text-ink">
                <PlainText text={doc.title} />
              </Link>
              <span className="block text-xs text-muted">
                {SOURCE_LABEL[doc.source] ?? doc.source} · {accessLabel(doc.access)} ·{' '}
                {doc.editable ? 'bearbeitbar' : doc.source === 'articles' ? 'nur lesbar für dich' : 'nur lesbar'}
              </span>
            </ListCard>
          ))}
        </ul>
      </Panel>
      {management && <SyncStatus />}
    </>
  )
}
