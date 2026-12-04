import { Alert } from '../components/ui'
import { Panel } from '../work/components'
import { formatTime, pipelineCode } from '../work/labels'
import { usePipelines } from '../work/queries'

const DIRECTION = { read: 'lesen', write: 'schreiben' } as const

/** The last call of each n8n pipeline since the app records it, only for management (decision 0040). */
export function PipelinesPage() {
  const pipelines = usePipelines()
  return (
    <Panel title="Pipelines">
      <p className="mb-3 text-sm text-slate-600">
        Eine Pipeline erscheint nach ihrem ersten Aufruf durch die App. Fehler zählen, solange der letzte jünger als ein Tag ist.
      </p>
      {pipelines.error !== null && <Alert>{pipelines.error.message}</Alert>}
      {pipelines.isPending && <p className="text-sm text-slate-600">Lade …</p>}
      {pipelines.data?.length === 0 && <p className="text-sm text-slate-600">Noch keine Pipeline aufgerufen.</p>}
      <ul className="divide-y divide-slate-200">
        {pipelines.data?.map((pipeline) => (
          <li key={`${pipeline.system}/${pipeline.direction}`} className="py-3">
            <h3 className="font-medium text-slate-900">
              {pipeline.system}, {DIRECTION[pipeline.direction]}
            </h3>
            <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-slate-700">
              <dt>Letzter Aufruf</dt>
              <dd>
                {formatTime(pipeline.last_run_at)}, {pipelineCode(pipeline.code)}, {pipeline.duration_ms} ms
              </dd>
              <dt>Letzter Erfolg</dt>
              <dd>{pipeline.last_ok_at === null ? '–' : formatTime(pipeline.last_ok_at)}</dd>
              <dt>Fehler</dt>
              <dd>
                {pipeline.failures_since === null
                  ? 'keine am letzten Tag'
                  : `${String(pipeline.failures)} seit ${formatTime(pipeline.failures_since)}`}
                {pipeline.last_error_at !== null &&
                  pipeline.last_error_code !== null &&
                  `; zuletzt ${formatTime(pipeline.last_error_at)}: ${pipelineCode(pipeline.last_error_code)}`}
              </dd>
            </dl>
          </li>
        ))}
      </ul>
    </Panel>
  )
}
