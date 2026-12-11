import { Link } from 'react-router'
import type { BenchmarkRun } from '../api/client'
import { Alert } from '../components/ui'
import { byQuality, figure, latestPerModel, ranked, RUN_STATUS, TEST_SETS } from '../work/benchmark'
import { InfoTip, Panel } from '../work/components'
import { formatTime } from '../work/labels'
import { ModelName } from '../work/modelName'
import { useBenchmarkRuns } from '../work/queries'

const PERCENT = new Intl.NumberFormat('de-DE', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const EUR = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR', maximumSignificantDigits: 2 })

function number(value: string | number | null): number | null {
  return value === null ? null : Number(value)
}

function percent(value: string | null): string {
  return value === null ? '–' : `${PERCENT.format(Number(value))} %`
}

function euro(value: string | null): string {
  return value === null ? '–' : EUR.format(Number(value))
}

/**
 * A ranking as horizontal bars from left to right (11.12.2026): the best model on top, the name with
 * its EU badge in front. HTML instead of a chart, because a chart draws its labels as plain text.
 */
function RankBars(props: {
  runs: BenchmarkRun[]
  label: string
  value: (run: BenchmarkRun) => number | null
  format: (value: number) => string
  best: 'high' | 'low'
  scale?: number
}) {
  const rows = ranked(props.runs, props.value, props.best)
  const max = props.scale ?? Math.max(0, ...rows.map((row) => row.value ?? 0))
  return (
    <figure aria-label={props.label}>
      <figcaption className="text-sm font-medium text-ink">{props.label}</figcaption>
      <ol className="mt-2 space-y-1.5">
        {rows.map(({ run, value }) => (
          <li key={run.id} className="grid grid-cols-[minmax(0,18rem)_minmax(0,1fr)_5rem] items-center gap-3 text-sm">
            <ModelName id={run.model} />
            <span aria-hidden="true" className="h-2.5 rounded bg-raised">
              <span
                className="block h-2.5 rounded bg-ink"
                style={{ width: `${String(value === null || max <= 0 ? 0 : (value / max) * 100)}%` }}
              />
            </span>
            <span className="text-right text-muted tabular-nums">{value === null ? '–' : props.format(value)}</span>
          </li>
        ))}
      </ol>
    </figure>
  )
}

function Comparison({ runs }: { runs: BenchmarkRun[] }) {
  if (runs.length === 0) return <p className="text-sm text-muted">Noch kein abgeschlossener Lauf.</p>
  return (
    <>
      <div className="space-y-5">
        <RankBars
          runs={runs}
          label="Qualität in %"
          value={(run) => number(run.quality_pct)}
          format={(value) => `${PERCENT.format(value)} %`}
          best="high"
          scale={100}
        />
        <RankBars
          runs={runs}
          label="Kosten je Vorgang in EUR"
          value={(run) => number(run.cost_per_case_eur)}
          format={(value) => EUR.format(value)}
          best="low"
        />
      </div>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-left text-sm text-ink">
          <thead>
            <tr className="border-b border-line">
              <th className="py-1 pr-3">Modell</th>
              <th className="py-1 pr-3">Qualität</th>
              <th className="py-1 pr-3">Tool-Erfolg</th>
              <th className="py-1 pr-3">Latenz Median / p95</th>
              <th className="py-1 pr-3">Kosten je Vorgang</th>
              <th className="py-1 pr-3">Tokens ein / aus</th>
              <th className="py-1">Lauf</th>
            </tr>
          </thead>
          <tbody>
            {byQuality(runs).map((run) => (
              <tr key={run.id} className="border-b border-line">
                <td className="max-w-[15rem] py-1 pr-3">
                  <ModelName id={run.model} wrap />
                </td>
                <td className="py-1 pr-3">{percent(run.quality_pct)}</td>
                <td className="py-1 pr-3">{percent(run.tool_success_pct)}</td>
                <td className="py-1 pr-3">
                  {figure(run.latency_p50_ms, ' ms')} / {figure(run.latency_p95_ms, ' ms')}
                </td>
                <td className="py-1 pr-3">{euro(run.cost_per_case_eur)}</td>
                <td className="py-1 pr-3">
                  {figure(run.input_tokens)} / {figure(run.output_tokens)}
                </td>
                <td className="py-1">
                  <Link className="underline" to={`/benchmark/${run.id}`}>
                    {formatTime(run.started_at)}
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

/** Comparison of the models per test set (decision 0041), only for management. */
export function BenchmarkPage() {
  const runs = useBenchmarkRuns()
  return (
    <>
      <Panel title="Benchmark">
        <p className="text-sm text-muted">
          Je Testsatz der neueste Lauf jedes Modells.{' '}
          <InfoTip>
            Läufe startet die Leitung auf der Kommandozeile; Läufe mit echten Modellen kosten Geld und brauchen eine Freigabe.
          </InfoTip>
        </p>
        {runs.error !== null && <Alert>{runs.error.message}</Alert>}
        {runs.isPending && <p className="text-sm text-muted">Lade …</p>}
      </Panel>
      {runs.data !== undefined &&
        TEST_SETS.map((set) => (
          <Panel key={set.id} title={`${set.label} (${set.task})`}>
            <Comparison runs={latestPerModel(runs.data ?? [], set.id)} />
          </Panel>
        ))}
      {runs.data !== undefined && (
        <Panel title="Alle Läufe">
          {runs.data.length === 0 && <p className="text-sm text-muted">Noch kein Lauf.</p>}
          <ul className="divide-y divide-line text-sm text-ink">
            {runs.data.map((run) => (
              <li key={run.id} className="py-2">
                <Link className="underline" to={`/benchmark/${run.id}`}>
                  {formatTime(run.started_at)}: {run.test_set}, <ModelName id={run.model} />
                </Link>
                <span>
                  {' '}
                  – {RUN_STATUS[run.status]}, {run.cases_done} von {run.cases_total} Fällen
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  )
}
