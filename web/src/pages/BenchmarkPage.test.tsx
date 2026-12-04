import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { BenchmarkRun, BenchmarkRunDetail } from '../api/client'
import { renderApp } from '../test/app'
import { latestPerModel } from '../work/benchmark'

// jsdom has no canvas: the chart shows its values as an attribute instead.
vi.mock('react-chartjs-2', () => ({
  Bar: (props: { 'aria-label': string; data: { labels: string[]; datasets: { data: (number | null)[] }[] } }) => (
    <div
      role="img"
      aria-label={props['aria-label']}
      data-labels={props.data.labels.join(',')}
      data-values={JSON.stringify(props.data.datasets[0]?.data)}
    />
  ),
}))

afterEach(() => {
  vi.unstubAllGlobals()
})

const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }

function run(changes: Partial<BenchmarkRun>): BenchmarkRun {
  return {
    id: 'r1',
    test_set: 'wissen',
    model: 'eu.anthropic.claude-sonnet-5-5',
    task: 'triage',
    prompt_version: 'abcdef012345',
    judge_model: 'eu.anthropic.claude-opus-5-5',
    status: 'completed',
    code: null,
    started_at: '2026-12-04T10:00:00Z',
    finished_at: '2026-12-04T10:05:00Z',
    cases_total: 50,
    cases_done: 50,
    max_usd: '3',
    eur_per_usd: '0.9',
    quality_pct: '84.0',
    tool_success_pct: null,
    latency_p50_ms: 2100,
    latency_p95_ms: 5400,
    cost_per_case_eur: '0.004000',
    input_tokens: 250000,
    output_tokens: 9000,
    cost_usd: '0.22',
    judge_cost_usd: '0.11',
    ...changes,
  }
}

const RUNS: BenchmarkRun[] = [
  run({}),
  run({ id: 'r0', started_at: '2026-12-03T10:00:00Z', quality_pct: '10.0' }),
  run({ id: 'r2', model: 'eu.amazon.nova-2-lite-v1:0', quality_pct: '62.0', cost_per_case_eur: '0.000500' }),
  run({ id: 'r3', model: 'eu.anthropic.claude-haiku-4-5-20251001-v1:0', status: 'running', quality_pct: null }),
  run({ id: 'r4', test_set: 'werkzeuge', model: 'scripted', status: 'failed', code: 'RuntimeError' }),
  run({ id: 'r5', test_set: 'werkzeuge', model: 'scripted', status: 'cost_limit', cases_done: 12 }),
  run({ id: 'r6', model: 'scripted', quality_pct: '20.0' }),
]

it('compares only the newest finished run of each model', () => {
  expect(latestPerModel(RUNS, 'wissen').map((r) => r.id)).toEqual(['r2', 'r1'])
  expect(latestPerModel(RUNS, 'werkzeuge')).toEqual([])
})

it('shows the comparison per test set with charts, a table and all runs', async () => {
  renderApp('/benchmark', { 'GET /api/benchmark/runs': () => ({ body: RUNS }) }, MANAGEMENT)
  const knowledge = (await screen.findByRole('heading', { name: /Wissensfragen/ })).closest('section') as HTMLElement
  const quality = within(knowledge).getByRole('img', { name: 'Qualität in %' })
  expect(quality).toHaveAttribute('data-values', '[62,84]')
  expect(quality).toHaveAttribute('data-labels', 'eu.amazon.nova-2-lite-v1:0,eu.anthropic.claude-sonnet-5-5')
  expect(within(knowledge).getByRole('img', { name: 'Kosten je Vorgang in EUR' })).toHaveAttribute(
    'data-values',
    '[0.0005,0.004]',
  )
  expect(within(knowledge).getAllByRole('row')).toHaveLength(3)
  expect(within(knowledge).getAllByText('2100 ms / 5400 ms')).toHaveLength(2)
  const tools = screen.getByRole('heading', { name: /Tool-Aufgaben/ }).closest('section') as HTMLElement
  expect(within(tools).getByText('Noch kein abgeschlossener Lauf.')).toBeInTheDocument()
  const all = screen.getByRole('heading', { name: 'Alle Läufe' }).closest('section') as HTMLElement
  expect(within(all).getAllByRole('listitem')).toHaveLength(7)
  expect(within(all).getByText(/an der Kostengrenze beendet, 12 von 50 Fällen/)).toBeInTheDocument()
  expect(within(all).getByText(/fehlgeschlagen, 50 von 50 Fällen/)).toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Hauptnavigation' })
  expect(within(nav).getByRole('link', { name: 'Benchmark' })).toHaveAttribute('href', '/benchmark')
})

it('shows a run with its cases and the answers for the sample by hand', async () => {
  const detail: BenchmarkRunDetail = {
    ...run({}),
    results: [
      {
        case_id: 'W01',
        ok: true,
        score: '1',
        outcome: 'answer',
        code: 'ok',
        detail: 'Prüfmodell: same_facts (ok); Quelle getroffen',
        latency_ms: 2000,
        input_tokens: 5000,
        output_tokens: 200,
        cost_usd: '0.01',
        answer: 'Montag bis Freitag von 8 bis 17 Uhr.',
      },
    ],
  }
  renderApp('/benchmark/r1', { 'GET /api/benchmark/runs/r1': () => ({ body: detail }) }, MANAGEMENT)
  expect(await screen.findByText(/W01: richtig \(answer, ok\), 2000 ms/)).toBeInTheDocument()
  expect(screen.getByText(/Quelle getroffen/)).toBeInTheDocument()
  await userEvent.click(screen.getByText('Antwort'))
  expect(screen.getByText('Montag bis Freitag von 8 bis 17 Uhr.')).toBeInTheDocument()
  expect(screen.getByText(/Version abcdef012345/)).toBeInTheDocument()
})
