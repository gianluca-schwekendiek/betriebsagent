/**
 * Tiles added on 11.12.2026 (decision 0051): the models in use, the state of the systems, how
 * approvals were decided, and the model costs per task. Only counts and sums, never content.
 */
import { CircleAlert, CircleCheck, CircleX, TimerOff } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { ButtonGroup, GroupButton, StatusIcon } from './components'
import { formatMinutes, pipelineCode, syncCode, taskLabel } from './labels'
import { ModelName } from './modelName'
import type { Money } from './money'
import { useApprovalBalance, useKnowledgeStatus, useModelUsage, usePipelines, useTaskCosts } from './queries'

function Period({ value, onChange, choices }: { value: number; onChange: (days: number) => void; choices: [number, string][] }) {
  return (
    <ButtonGroup label="Zeitraum">
      {choices.map(([days, label]) => (
        <GroupButton key={days} pressed={value === days} onClick={() => onChange(days)} className="px-2.5 py-1 text-xs">
          {label}
        </GroupButton>
      ))}
    </ButtonGroup>
  )
}

const WEEKS: [number, string][] = [
  [7, '7 Tage'],
  [30, '30 Tage'],
]

function Loading({ pending, error }: { pending: boolean; error: Error | null }) {
  if (error !== null) return <p className="text-sm text-muted">Nicht verfügbar.</p>
  return pending ? <p className="text-sm text-muted">Lade …</p> : null
}

/** Calls, tokens, costs and the median duration per model, today or the last week. */
export function ModelUsageTile({ money }: { money: Money }) {
  const [days, setDays] = useState(1)
  const usage = useModelUsage(days)
  const rows = usage.data ?? []
  return (
    <div className="flex h-full flex-col gap-2">
      <Period value={days} onChange={setDays} choices={[[1, 'Heute'], [7, '7 Tage']]} />
      <Loading pending={usage.isPending} error={usage.error} />
      {usage.data !== undefined && rows.length === 0 && <p className="text-sm text-muted">Keine Modellaufrufe.</p>}
      <ul className="divide-y divide-line text-sm">
        {rows.map((row) => (
          <li key={row.model} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-1.5">
            <span className="min-w-0 flex-1">
              <ModelName id={row.model} />
            </span>
            <span className="text-muted">{row.calls} Aufrufe</span>
            {row.failed_calls > 0 && (
              <span className="inline-flex items-center gap-1 text-muted">
                {row.failed_calls}
                <StatusIcon tone="err" icon={CircleAlert} label="fehlgeschlagen" />
              </span>
            )}
            <span className="text-muted tabular-nums">
              {row.median_ms === null ? '–' : `${String(row.median_ms)} ms`}
            </span>
            <span className="tabular-nums">
              {money.format(row.cost_usd)}
              {row.unpriced_calls > 0 && <span className="text-muted"> + {row.unpriced_calls} ohne Preis</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

const FAILED_PIPELINE = new Set(['ok', 'not_found'])

/** Pipelines and the knowledge sync: what works, and what failed last. */
export function SystemHealthTile() {
  const pipelines = usePipelines()
  const sources = useKnowledgeStatus()
  const brokenPipelines = (pipelines.data ?? []).filter((p) => !FAILED_PIPELINE.has(p.code))
  const brokenSources = (sources.data ?? []).filter((s) => s.code !== null)
  return (
    <div className="space-y-2 text-sm">
      <Loading pending={pipelines.isPending || sources.isPending} error={pipelines.error ?? sources.error} />
      {pipelines.data !== undefined && (
        <p className="flex items-center gap-2">
          <StatusIcon
            tone={brokenPipelines.length === 0 ? 'ok' : 'err'}
            icon={brokenPipelines.length === 0 ? CircleCheck : CircleAlert}
            label={brokenPipelines.length === 0 ? 'in Ordnung' : 'Fehler'}
          />
          <Link to="/pipelines" className="hover:underline">
            Pipelines: {pipelines.data.length - brokenPipelines.length} von {pipelines.data.length} in Ordnung
          </Link>
        </p>
      )}
      {brokenPipelines.map((p) => (
        <p key={`${p.system}/${p.direction}`} className="pl-7 text-xs text-muted">
          {p.system}, {p.direction === 'read' ? 'lesen' : 'schreiben'}: {pipelineCode(p.code)}
        </p>
      ))}
      {sources.data !== undefined && (
        <p className="flex items-center gap-2">
          <StatusIcon
            tone={brokenSources.length === 0 ? 'ok' : 'err'}
            icon={brokenSources.length === 0 ? CircleCheck : CircleAlert}
            label={brokenSources.length === 0 ? 'in Ordnung' : 'Fehler'}
          />
          <Link to="/wissen" className="hover:underline">
            Wissensabgleich: {sources.data.length - brokenSources.length} von {sources.data.length} Quellen in Ordnung
          </Link>
        </p>
      )}
      {brokenSources.map((s) => (
        <p key={s.source} className="pl-7 text-xs text-muted">
          {s.source}: {syncCode(s.code)}
        </p>
      ))}
    </div>
  )
}

/** Approved, rejected and lapsed in the own areas, and the median time to the decision. */
export function ApprovalBalanceTile() {
  const [days, setDays] = useState(7)
  const balance = useApprovalBalance(days)
  const data = balance.data
  return (
    <div className="flex h-full flex-col gap-2">
      <Period value={days} onChange={setDays} choices={WEEKS} />
      <Loading pending={balance.isPending} error={balance.error} />
      {data !== undefined && (
        <>
          <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-lg font-semibold">
            <span className="inline-flex items-center gap-1">
              {data.approved}
              <StatusIcon tone="ok" icon={CircleCheck} label="freigegeben" />
            </span>
            <span className="inline-flex items-center gap-1">
              {data.rejected}
              <StatusIcon tone="err" icon={CircleX} label="abgelehnt" />
            </span>
            <span className="inline-flex items-center gap-1">
              {data.lapsed}
              <StatusIcon tone="info" icon={TimerOff} label="abgelaufen oder zurückgezogen" />
            </span>
          </p>
          <p className="text-xs text-muted">
            Bis zur Entscheidung im Mittel (Median):{' '}
            {data.median_minutes === null ? 'keine Entscheidung' : formatMinutes(data.median_minutes)}
          </p>
        </>
      )}
    </div>
  )
}

/** Model costs per task, the most expensive first. */
export function TaskCostsTile({ money }: { money: Money }) {
  const [days, setDays] = useState(7)
  const costs = useTaskCosts(days)
  const rows = costs.data ?? []
  return (
    <div className="flex h-full flex-col gap-2">
      <Period value={days} onChange={setDays} choices={WEEKS} />
      <Loading pending={costs.isPending} error={costs.error} />
      {costs.data !== undefined && rows.length === 0 && <p className="text-sm text-muted">Keine Modellkosten.</p>}
      <ul className="divide-y divide-line text-sm">
        {rows.map((row) => (
          <li key={row.task} className="flex items-center gap-3 py-1.5">
            <span className="min-w-0 flex-1 truncate">
              {row.task === 'deleted' ? 'Gelöschte Vorgänge' : taskLabel(row.task)}
            </span>
            <span className="text-muted">{row.cases} Vorgänge</span>
            <span className="tabular-nums">
              {money.format(row.cost_usd)}
              {row.unpriced_calls > 0 && <span className="text-muted"> + {row.unpriced_calls} ohne Preis</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
