import { useParams } from 'react-router'
import { Alert } from '../components/ui'
import { figure, RUN_STATUS } from '../work/benchmark'
import { Panel, PlainText } from '../work/components'
import { formatTime } from '../work/labels'
import { useBenchmarkRun } from '../work/queries'

/** One run with every case and the answers to the test questions, for the sample by hand. */
export function BenchmarkRunPage() {
  const { id = '' } = useParams()
  const run = useBenchmarkRun(id)
  if (run.isPending) return <p className="p-6 text-slate-600">Lade …</p>
  if (run.data === undefined) {
    return <Panel title="Lauf">{run.error !== null && <Alert>{run.error.message}</Alert>}</Panel>
  }
  const item = run.data
  return (
    <>
      <Panel title={`Lauf ${item.test_set}: ${item.model}`}>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-slate-700">
          <dt>Stand</dt>
          <dd>
            {RUN_STATUS[item.status]}
            {item.code !== null && ` (${item.code})`}, {item.cases_done} von {item.cases_total} Fällen
          </dd>
          <dt>Gestartet</dt>
          <dd>{formatTime(item.started_at)}</dd>
          <dt>Aufgabe, Prompt</dt>
          <dd>
            {item.task}, Version {item.prompt_version}
          </dd>
          <dt>Prüfmodell</dt>
          <dd className="break-all">{item.judge_model ?? '–'}</dd>
          <dt>Qualität</dt>
          <dd>{figure(item.quality_pct, ' %')}</dd>
          <dt>Tool-Erfolg</dt>
          <dd>{figure(item.tool_success_pct, ' %')}</dd>
          <dt>Latenz</dt>
          <dd>
            Median {figure(item.latency_p50_ms, ' ms')}, p95 {figure(item.latency_p95_ms, ' ms')}
          </dd>
          <dt>Kosten</dt>
          <dd>
            {figure(item.cost_per_case_eur, ' EUR')} je Vorgang; gesamt {figure(item.cost_usd, ' USD')}, Prüfmodell{' '}
            {figure(item.judge_cost_usd, ' USD')}; Kurs {figure(item.eur_per_usd)}
          </dd>
          <dt>Tokens</dt>
          <dd>
            {figure(item.input_tokens)} ein, {figure(item.output_tokens)} aus
          </dd>
        </dl>
      </Panel>
      <Panel title="Fälle">
        <ul className="divide-y divide-slate-200 text-sm text-slate-700">
          {item.results.map((result) => (
            <li key={result.case_id} className="py-2">
              <p className="font-medium text-slate-900">
                {result.case_id}: {result.ok ? 'richtig' : 'falsch'} ({result.outcome}, {result.code}),{' '}
                {result.latency_ms} ms
              </p>
              {result.detail !== null && <p className="text-xs text-slate-600">{result.detail}</p>}
              {result.answer !== null && (
                <details className="mt-1">
                  <summary className="cursor-pointer text-xs text-slate-600">Antwort</summary>
                  <PlainText text={result.answer} />
                </details>
              )}
            </li>
          ))}
        </ul>
      </Panel>
    </>
  )
}
