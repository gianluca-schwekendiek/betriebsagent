import { CircleAlert, CircleCheck } from 'lucide-react'
import { useSession } from '../auth/session'
import { Alert } from '../components/ui'
import { ConnectedSystems } from '../work/connections'
import { InfoTip, ListCard, Panel, StatusIcon } from '../work/components'
import { formatTime, pipelineCode } from '../work/labels'
import { usePipelines } from '../work/queries'

const DIRECTION = { read: 'lesen', write: 'schreiben' } as const
// A missing object is an answer, not a fault of the pipeline.
const FINE = new Set(['ok', 'not_found'])

/** The last call of each n8n pipeline since the app records it, only for management (decision 0040). */
function PipelineCalls() {
  const pipelines = usePipelines()
  return (
    <Panel title="Pipelines">
      <p className="mb-3 text-sm text-muted">
        Letzter Aufruf je n8n-Pipeline.{' '}
        <InfoTip>
          Eine Pipeline erscheint nach ihrem ersten Aufruf durch die App. Fehler zählen, solange der letzte jünger als ein
          Tag ist.
        </InfoTip>
      </p>
      {pipelines.error !== null && <Alert>{pipelines.error.message}</Alert>}
      {pipelines.isPending && <p className="text-sm text-muted">Lade …</p>}
      {pipelines.data?.length === 0 && <p className="text-sm text-muted">Noch keine Pipeline aufgerufen.</p>}
      <ul className="space-y-1">
        {pipelines.data?.map((pipeline) => (
          <ListCard key={`${pipeline.system}/${pipeline.direction}`}>
            <div className="flex items-center gap-2">
              <h3 className="flex-1 font-medium text-ink">
                {pipeline.system}, {DIRECTION[pipeline.direction]}
              </h3>
              {FINE.has(pipeline.code) ? (
                <StatusIcon tone="ok" icon={CircleCheck} label="in Ordnung" />
              ) : (
                <StatusIcon tone="err" icon={CircleAlert} label="gestört" />
              )}
            </div>
            <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-ink">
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
          </ListCard>
        ))}
      </ul>
    </Panel>
  )
}

/**
 * Connected systems for management and admins (decision 0053). The calls stay as before: the
 * server answers them for management and shows its refusal to everyone else, except to admins.
 */
export function PipelinesPage() {
  const roles = useSession().data?.user?.roles ?? []
  const management = roles.includes('management')
  const admin = roles.includes('admin')
  return (
    <>
      {(management || admin) && <ConnectedSystems />}
      {(management || !admin) && <PipelineCalls />}
    </>
  )
}
