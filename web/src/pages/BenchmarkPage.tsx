import { BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip } from 'chart.js'
import { Bar } from 'react-chartjs-2'
import { Link } from 'react-router'
import type { BenchmarkRun } from '../api/client'
import { Alert } from '../components/ui'
import { figure, latestPerModel, RUN_STATUS, TEST_SETS } from '../work/benchmark'
import { InfoTip, Panel } from '../work/components'
import { formatTime } from '../work/labels'
import { useBenchmarkRuns } from '../work/queries'

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend)
// Graphit (decision 0051): axis text in the muted grey, grid lines like the other lines.
ChartJS.defaults.color = '#a1a1aa'
ChartJS.defaults.borderColor = '#232327'

function Chart({ runs, label, value }: { runs: BenchmarkRun[]; label: string; value: (run: BenchmarkRun) => number | null }) {
  const data = {
    labels: runs.map((run) => run.model),
    datasets: [{ label, data: runs.map((run) => value(run)), backgroundColor: '#ececee' }],
  }
  return (
    <div className="h-48">
      <Bar
        data={data}
        options={{ maintainAspectRatio: false, plugins: { legend: { display: false } } }}
        aria-label={label}
        role="img"
      />
    </div>
  )
}

function number(value: string | number | null): number | null {
  return value === null ? null : Number(value)
}

function Comparison({ runs }: { runs: BenchmarkRun[] }) {
  if (runs.length === 0) return <p className="text-sm text-muted">Noch kein abgeschlossener Lauf.</p>
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <p className="text-sm font-medium text-ink">Qualität in %</p>
          <Chart runs={runs} label="Qualität in %" value={(run) => number(run.quality_pct)} />
        </div>
        <div>
          <p className="text-sm font-medium text-ink">Kosten je Vorgang in EUR</p>
          <Chart runs={runs} label="Kosten je Vorgang in EUR" value={(run) => number(run.cost_per_case_eur)} />
        </div>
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
            {runs.map((run) => (
              <tr key={run.id} className="border-b border-line">
                <td className="py-1 pr-3 break-all">{run.model}</td>
                <td className="py-1 pr-3">{figure(run.quality_pct, ' %')}</td>
                <td className="py-1 pr-3">{figure(run.tool_success_pct, ' %')}</td>
                <td className="py-1 pr-3">
                  {figure(run.latency_p50_ms, ' ms')} / {figure(run.latency_p95_ms, ' ms')}
                </td>
                <td className="py-1 pr-3">{figure(run.cost_per_case_eur, ' EUR')}</td>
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
                  {formatTime(run.started_at)}: {run.test_set}, {run.model}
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
