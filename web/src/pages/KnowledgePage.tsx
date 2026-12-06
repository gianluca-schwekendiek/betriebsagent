import { useState } from 'react'
import { Link } from 'react-router'
import type { KnowledgeList } from '../api/client'
import { useSession } from '../auth/session'
import { Alert, Button } from '../components/ui'
import { Panel, PlainText } from '../work/components'
import { accessLabel, documentPath, SOURCE_LABEL } from '../work/knowledge'
import { formatTime, syncCode } from '../work/labels'
import { useKnowledgeDocuments, useKnowledgeStatus } from '../work/queries'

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
          <li key={tile.label} className="rounded-md border border-slate-200 px-3 py-2">
            <span className="block text-xs text-slate-600">{tile.label}</span>
            <span className="text-lg font-semibold text-slate-900">{tile.value}</span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-slate-600">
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
      {sources.isPending && <p className="text-sm text-slate-600">Lade …</p>}
      {sources.data?.length === 0 && <p className="text-sm text-slate-600">Noch kein Abgleich gelaufen.</p>}
      <ul className="divide-y divide-slate-200">
        {sources.data?.map((source) => (
          <li key={source.source} className="py-3">
            <h3 className="font-medium text-slate-900">{SOURCE_LABEL[source.source] ?? source.source}</h3>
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
        <p className="mb-3 text-sm text-slate-700">
          Hier steht, was der Agent für seine Antworten nutzt, soweit du es lesen darfst. Artikel lassen sich hier
          bearbeiten; Dateien und Tickets kommen aus ihren Quellen und sind nur lesbar.
        </p>
        {list.error !== null && <Alert>{list.error.message}</Alert>}
        {list.data !== undefined && <Overview overview={list.data.overview} />}
        <form
          className="mt-4 flex flex-wrap items-end gap-3"
          role="search"
          onSubmit={(event) => {
            event.preventDefault()
            setQuery(input.trim())
          }}
        >
          <label className="block flex-1 text-sm text-slate-700">
            Suche in Titel und Text
            <input
              className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              maxLength={200}
            />
          </label>
          <label className="block text-sm text-slate-700">
            Quelle
            <select
              className="mt-1 block rounded-md border border-slate-300 px-3 py-2"
              value={source}
              onChange={(event) => setSource(event.target.value)}
            >
              <option value="">Alle</option>
              {Object.entries(SOURCE_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <Button small type="submit">
            Suchen
          </Button>
          {list.data?.may_create === true && (
            <Link to="/wissen/neu" className="text-sm font-medium underline">
              Neuer Artikel
            </Link>
          )}
        </form>
        {list.isPending && <p className="mt-3 text-sm text-slate-600">Lade …</p>}
        {list.data?.documents.length === 0 && <p className="mt-3 text-sm text-slate-600">Nichts gefunden.</p>}
        <ul aria-label="Dokumente" className="mt-3 divide-y divide-slate-200">
          {list.data?.documents.map((doc) => (
            <li key={`${doc.source}/${doc.external_id}`} className="py-2">
              <Link to={documentPath(doc.source, doc.external_id)} className="font-medium text-slate-900 underline">
                <PlainText text={doc.title} />
              </Link>
              <span className="block text-xs text-slate-600">
                {SOURCE_LABEL[doc.source] ?? doc.source} · {accessLabel(doc.access)} ·{' '}
                {doc.editable ? 'bearbeitbar' : doc.source === 'articles' ? 'nur lesbar für dich' : 'nur lesbar'}
              </span>
            </li>
          ))}
        </ul>
      </Panel>
      {management && <SyncStatus />}
    </>
  )
}
